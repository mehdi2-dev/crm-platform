"""Bağımlılık bağlama (composition root). Adaptörler burada port'lara takılır."""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from types import SimpleNamespace

import httpx
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

import crm.platform.models  # noqa: F401 - tüm tabloları metadata'ya kaydeder
from crm.config import Settings
from crm.modules.audit.adapters.outbound.sql import SqlAuditReader
from crm.modules.audit.application.queries import AuditFilters, ListAuditLogs
from crm.modules.audit.facade import audit_logger_factory
from crm.modules.catalog.adapters.outbound.cache import RedisCatalogCache
from crm.modules.catalog.application import use_cases as catalog_uc
from crm.modules.customers.application import use_cases as customers_uc
from crm.modules.identity.adapters.outbound.security import BcryptPasswordHasher, RsaTokenIssuer
from crm.modules.identity.adapters.outbound.uow import SqlIdentityUnitOfWork
from crm.modules.identity.composition import IdentityUseCases, build_identity
from crm.modules.identity.facade import make_actor_provider
from crm.modules.leads.application import use_cases as leads_uc
from crm.modules.quotes.adapters.outbound.rpc_preview import RabbitRpcPreviewRenderer
from crm.modules.quotes.application.use_cases import Quotes
from crm.modules.reporting_requests.adapters.outbound.sql import SqlReportRequestRepository
from crm.modules.reporting_requests.application.use_cases import Reports, apply_report_result
from crm.modules.sales.application.use_cases import Sales
from crm.modules.tasks.application.use_cases import (
    Activities,
    Tasks,
    create_first_call_task,
    detect_overdue,
)
from crm.platform.clock import SystemClock
from crm.platform.db import make_engine, make_session_factory
from crm.platform.redis import (
    RedisAuthCache,
    RedisCache,
    RedisLoginRateLimiter,
    RedisSaleLock,
    make_client,
)
from crm.platform.system_status import (
    HttpHealthProbe,
    RabbitManagementClient,
    SystemStatusService,
    parse_targets,
)
from crm.platform.uow import SqlAlchemyUnitOfWork
from crm.shared.application.pagination import PageRequest
from crm.shared.domain.access import Actor
from crm.wiring import (
    OwnedRecordsTeamMover,
    SessionTasksView,
    SqlCatalogUnitOfWork,
    SqlCustomersUnitOfWork,
    SqlLeadsUnitOfWork,
    SqlQuotesUnitOfWork,
    SqlReportsUnitOfWork,
    SqlSalesUnitOfWork,
    SqlTasksUnitOfWork,
)
from crm_common.jwt import TokenVerifier, load_public_keys
from crm_messaging.idempotency import Handler
from crm_messaging.rpc import RpcClient
from crm_messaging.topology import PDF_RPC_EXCHANGE


@dataclass
class Container:
    settings: Settings

    @cached_property
    def engine(self) -> Engine:
        return make_engine(self.settings.database_url, pool_size=self.settings.db_pool_size)

    @cached_property
    def session_factory(self) -> sessionmaker[Session]:
        return make_session_factory(self.engine)

    @cached_property
    def clock(self) -> SystemClock:
        return SystemClock()

    @cached_property
    def redis(self):
        return make_client(self.settings.redis_url)

    @cached_property
    def cache(self) -> RedisCache:
        return RedisCache(self.redis)

    def unit_of_work(self) -> SqlAlchemyUnitOfWork:
        return SqlAlchemyUnitOfWork(self.session_factory, audit_logger_factory)

    def identity_unit_of_work(self) -> SqlIdentityUnitOfWork:
        return SqlIdentityUnitOfWork(self.session_factory, audit_logger_factory)

    # --- kimlik ---------------------------------------------------------------------
    @cached_property
    def token_verifier(self) -> TokenVerifier:
        return TokenVerifier(load_public_keys(self.settings.jwt_public_keys))

    @cached_property
    def token_issuer(self) -> RsaTokenIssuer:
        if not self.settings.jwt_private_key_file:
            raise RuntimeError("CRM_JWT_PRIVATE_KEY_FILE ayarlı değil")
        key = Path(self.settings.jwt_private_key_file).read_text()
        return RsaTokenIssuer(key, self.settings.jwt_kid)

    @cached_property
    def password_hasher(self) -> BcryptPasswordHasher:
        return BcryptPasswordHasher(self.settings.bcrypt_rounds)

    @cached_property
    def actor_provider(self):
        return make_actor_provider(self.session_factory, self.cache)

    @cached_property
    def identity(self) -> IdentityUseCases:
        return build_identity(
            self.identity_unit_of_work,
            hasher=self.password_hasher,
            tokens=self.token_issuer,
            limiter=RedisLoginRateLimiter(self.redis),
            cache=RedisAuthCache(self.cache),
            mover=OwnedRecordsTeamMover(),
            clock=self.clock,
        )

    # --- lead ve müşteri ------------------------------------------------------------
    def leads_unit_of_work(self) -> SqlLeadsUnitOfWork:
        return SqlLeadsUnitOfWork(self.session_factory, audit_logger_factory)

    def customers_unit_of_work(self) -> SqlCustomersUnitOfWork:
        return SqlCustomersUnitOfWork(self.session_factory, audit_logger_factory)

    @cached_property
    def leads(self) -> SimpleNamespace:
        uow, clock = self.leads_unit_of_work, self.clock
        return SimpleNamespace(
            list=leads_uc.ListLeads(uow),
            get=leads_uc.GetLead(uow),
            create=leads_uc.CreateLead(uow, clock),
            update=leads_uc.UpdateLead(uow, clock),
            delete=leads_uc.DeleteLead(uow, clock),
            change_status=leads_uc.ChangeLeadStatus(uow, clock),
            assign=leads_uc.AssignLead(uow, clock),
            convert=leads_uc.ConvertLead(uow, clock),
            check_duplicates=leads_uc.CheckDuplicates(uow),
        )

    @cached_property
    def customers(self) -> SimpleNamespace:
        uow, clock = self.customers_unit_of_work, self.clock
        return SimpleNamespace(
            list=customers_uc.ListCustomers(uow),
            get=customers_uc.GetCustomer(uow),
            create=customers_uc.CreateCustomer(uow, clock),
            update=customers_uc.UpdateCustomer(uow, clock),
            delete=customers_uc.DeleteCustomer(uow, clock),
            assign=customers_uc.AssignCustomer(uow, clock),
            contacts=customers_uc.ManageContacts(uow, clock),
        )

    # --- katalog, teklif, satış -----------------------------------------------------
    @cached_property
    def catalog(self) -> SimpleNamespace:
        uow = lambda: SqlCatalogUnitOfWork(self.session_factory, audit_logger_factory)  # noqa: E731
        return SimpleNamespace(
            categories=catalog_uc.Categories(uow, self.clock, self.catalog_cache),
            products=catalog_uc.Products(uow, self.clock, self.catalog_cache),
        )

    @cached_property
    def catalog_cache(self) -> RedisCatalogCache:
        return RedisCatalogCache(self.cache)

    @cached_property
    def quote_previewer(self) -> RabbitRpcPreviewRenderer:
        client = RpcClient(self.settings.amqp_url, PDF_RPC_EXCHANGE, "pdf.rpc.render-preview")
        return RabbitRpcPreviewRenderer(client)

    @cached_property
    def quotes(self) -> Quotes:
        return Quotes(
            lambda: SqlQuotesUnitOfWork(self.session_factory, audit_logger_factory),
            self.clock,
            self.quote_previewer,
        )

    @cached_property
    def sales(self) -> Sales:
        return Sales(
            lambda: SqlSalesUnitOfWork(
                self.session_factory,
                audit_logger_factory,
                on_stock_change=self.catalog_cache.invalidate,
            ),
            self.clock,
            RedisSaleLock(self.redis),
        )

    # --- görevler ve aktiviteler ----------------------------------------------------
    def tasks_unit_of_work(self) -> SqlTasksUnitOfWork:
        return SqlTasksUnitOfWork(self.session_factory, audit_logger_factory)

    @cached_property
    def tasks(self) -> Tasks:
        return Tasks(self.tasks_unit_of_work, self.clock)

    @cached_property
    def activities(self) -> Activities:
        return Activities(self.tasks_unit_of_work, self.clock)

    def detect_overdue_tasks(self) -> int:
        """Scheduler: gecikmiş görevleri işaretler ve `TaskOverdue` yazar (tek transaction)."""
        with self.tasks_unit_of_work() as uow:
            count = detect_overdue(uow, self.clock.now())
            uow.commit()
            return count

    # --- rapor talepleri ------------------------------------------------------------
    @cached_property
    def reports(self) -> Reports:
        return Reports(
            lambda: SqlReportsUnitOfWork(self.session_factory, audit_logger_factory), self.clock
        )

    # --- sistem durumu ---------------------------------------------------------------
    @cached_property
    def system_status(self) -> SystemStatusService:
        client = httpx.Client(timeout=self.settings.health_timeout_seconds)
        return SystemStatusService(
            HttpHealthProbe(client),
            RabbitManagementClient(client, self.settings.rabbitmq_api_url, self.settings.amqp_url),
            parse_targets(self.settings.health_targets),
            self.clock,
        )

    def list_audit_logs(self, actor: Actor, filters: AuditFilters, page: PageRequest):
        with self.session_factory() as session:
            return ListAuditLogs(SqlAuditReader(session))(actor, filters, page)

    def consumer_handlers(self) -> dict[str, Handler]:
        """`crm-consumer` kuyruk adı → handler. Handler, idempotency kaydıyla aynı session'da
        çalışır (ADR-0013)."""

        def first_call(envelope, session) -> None:
            create_first_call_task(
                SessionTasksView(session), envelope.payload, envelope.message_id, self.clock.now()
            )

        def report_result(envelope, session) -> None:
            apply_report_result(
                SqlReportRequestRepository(session), envelope.event_type, envelope.payload
            )

        return {
            "crm.lead-assigned": first_call,
            "crm.report-completed": report_result,
            "crm.report-failed": report_result,
        }
