"""Giriş, refresh rotasyonu, çıkış ve kendi parolasını değiştirme (ADR-0004)."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from crm.modules.identity.application.ports import (
    AccessToken,
    AuthCache,
    IdentityUnitOfWork,
    LoginRateLimiter,
    PasswordHasher,
    TokenIssuer,
)
from crm.modules.identity.domain.model import PasswordPolicy, User
from crm.shared.application.ports import Clock
from crm.shared.domain.access import Actor
from crm.shared.domain.errors import NotFound, Unauthenticated, ValidationFailed

logger = logging.getLogger(__name__)
REFRESH_TTL = timedelta(days=7)
UowFactory = Callable[[], IdentityUnitOfWork]


@dataclass(frozen=True, slots=True)
class Session:
    access: AccessToken
    refresh_token: str
    refresh_expires_at: datetime
    user: User
    permissions: frozenset[str]


def _invalid_credentials() -> Unauthenticated:
    return Unauthenticated("invalid_credentials", "E-posta veya parola hatalı.")


def _invalid_refresh() -> Unauthenticated:
    return Unauthenticated("invalid_refresh_token", "Oturum yenilenemedi; tekrar giriş yapın.")


class _SessionIssuer:
    def __init__(self, tokens: TokenIssuer, clock: Clock) -> None:
        self._tokens = tokens
        self._clock = clock

    def open(
        self, uow: IdentityUnitOfWork, user: User, family_id: uuid.UUID
    ) -> tuple[uuid.UUID, Session]:
        expires = self._clock.now() + REFRESH_TTL
        token_id, raw = uow.refresh_tokens.create(user.id, family_id, expires)
        session = Session(
            access=self._tokens.issue(user),
            refresh_token=raw,
            refresh_expires_at=expires,
            user=user,
            permissions=uow.roles.permissions_for(user.role),
        )
        return token_id, session


class Login:
    def __init__(
        self,
        uow: UowFactory,
        hasher: PasswordHasher,
        tokens: TokenIssuer,
        limiter: LoginRateLimiter,
        clock: Clock,
    ) -> None:
        self._uow = uow
        self._hasher = hasher
        self._limiter = limiter
        self._clock = clock
        self._sessions = _SessionIssuer(tokens, clock)

    def __call__(self, email: str, password: str, client_ip: str) -> Session:
        key = f"{email.strip().lower()}:{client_ip}"
        self._limiter.check(key)
        with self._uow() as uow:
            user = uow.users.get_by_email(email.strip().lower())
            valid = self._hasher.verify(password, user.password_hash if user else None)
            if user is None or not valid or not user.is_active:
                self._limiter.record_failure(key)
                logger.info("Başarısız giriş", extra={"reason": "credentials_or_inactive"})
                raise _invalid_credentials()
            user.last_login_at = self._clock.now()
            _, session = self._sessions.open(uow, user, uuid.uuid4())
            uow.commit()
        self._limiter.reset(key)
        logger.info("Giriş yapıldı", extra={"login_user_id": str(user.id)})
        return session


class RefreshSession:
    """Her kullanımda rotasyon. İptal edilmiş token tekrar gelirse tüm aile iptal edilir."""

    def __init__(self, uow: UowFactory, tokens: TokenIssuer, clock: Clock) -> None:
        self._uow = uow
        self._clock = clock
        self._sessions = _SessionIssuer(tokens, clock)

    def __call__(self, raw_token: str | None) -> Session:
        if not raw_token:
            raise _invalid_refresh()
        now = self._clock.now()
        with self._uow() as uow:
            record = uow.refresh_tokens.find(raw_token, for_update=True)
            if record is None:
                raise _invalid_refresh()
            if record.revoked_at is not None:
                uow.refresh_tokens.revoke_family(record.family_id, now)
                uow.commit()
                logger.warning(
                    "İptal edilmiş refresh token tekrar kullanıldı; aile iptal edildi",
                    extra={"family_id": str(record.family_id)},
                )
                raise _invalid_refresh()
            user = uow.users.get(record.user_id)
            if record.expires_at <= now or user is None or not user.is_active:
                uow.refresh_tokens.revoke_family(record.family_id, now)
                uow.commit()
                raise _invalid_refresh()
            new_id, session = self._sessions.open(uow, user, record.family_id)
            uow.refresh_tokens.mark_replaced(record.id, new_id, now)
            uow.commit()
        return session


class Logout:
    def __init__(self, uow: UowFactory, clock: Clock) -> None:
        self._uow = uow
        self._clock = clock

    def __call__(self, raw_token: str | None) -> None:
        if not raw_token:
            return
        with self._uow() as uow:
            record = uow.refresh_tokens.find(raw_token, for_update=True)
            if record is not None:
                uow.refresh_tokens.revoke_family(record.family_id, self._clock.now())
                uow.commit()


class GetMe:
    def __init__(self, uow: UowFactory) -> None:
        self._uow = uow

    def __call__(self, actor: Actor) -> tuple[User, frozenset[str]]:
        with self._uow() as uow:
            user = uow.users.get(actor.user_id)
            if user is None:
                raise NotFound()
            return user, uow.roles.permissions_for(user.role)


class ChangeOwnPassword:
    """Parola değişince kullanıcının tüm refresh token'ları iptal edilir."""

    def __init__(
        self, uow: UowFactory, hasher: PasswordHasher, cache: AuthCache, clock: Clock
    ) -> None:
        self._uow = uow
        self._hasher = hasher
        self._cache = cache
        self._clock = clock

    def __call__(self, actor: Actor, current_password: str, new_password: str) -> None:
        PasswordPolicy.check(new_password)
        with self._uow() as uow:
            user = uow.users.get(actor.user_id, for_update=True)
            if user is None:
                raise NotFound()
            if not self._hasher.verify(current_password, user.password_hash):
                raise ValidationFailed("invalid_current_password", "Mevcut parola hatalı.")
            user.password_hash = self._hasher.hash(new_password)
            user.updated_at = self._clock.now()
            uow.refresh_tokens.revoke_user(user.id, self._clock.now())
            uow.audit.record(
                actor=actor,
                action="user.password_changed",
                entity_type="user",
                entity_id=str(user.id),
                team_id=user.team_id,
                after={"password": "changed"},
            )
            uow.commit()
