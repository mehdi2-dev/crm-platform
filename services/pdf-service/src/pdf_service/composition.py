from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from crm_common.jwt import TokenVerifier, load_public_keys
from pdf_service.adapters.outbound.rendering import WeasyRenderer
from pdf_service.adapters.outbound.storage import LocalFileStorage
from pdf_service.config import Settings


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
    def renderer(self) -> WeasyRenderer:
        return WeasyRenderer()

    @cached_property
    def verifier(self) -> TokenVerifier:
        return TokenVerifier(load_public_keys(self.settings.jwt_public_keys))
