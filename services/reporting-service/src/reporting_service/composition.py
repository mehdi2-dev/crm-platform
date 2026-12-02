from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from functools import cached_property

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from crm_common.jwt import TokenVerifier, load_public_keys
from reporting_service.adapters.outbound.excel import ExcelReportGenerator
from reporting_service.adapters.outbound.jobs import job_stores
from reporting_service.adapters.outbound.storage import LocalFileStorage
from reporting_service.application.use_cases import ReportRunner
from reporting_service.config import Settings


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


@dataclass
class Container:
    settings: Settings

    @cached_property
    def engine(self) -> Engine:
        return create_engine(self.settings.database_url, pool_pre_ping=True)

    @cached_property
    def session_factory(self) -> sessionmaker[Session]:
        return sessionmaker(bind=self.engine, expire_on_commit=False)

    @cached_property
    def storage(self) -> LocalFileStorage:
        return LocalFileStorage(self.settings.files_dir)

    @cached_property
    def generator(self) -> ExcelReportGenerator:
        return ExcelReportGenerator(self.session_factory)

    @cached_property
    def runner(self) -> ReportRunner:
        return ReportRunner(
            job_stores(self.session_factory), self.generator, self.storage, SystemClock()
        )

    @cached_property
    def verifier(self) -> TokenVerifier:
        return TokenVerifier(load_public_keys(self.settings.jwt_public_keys))
