"""Parola hash'i (bcrypt) ve access token üretimi (RS256)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import bcrypt
import jwt

from crm.modules.identity.application.ports import AccessToken
from crm.modules.identity.domain.model import User
from crm_common.jwt import ALGORITHM, AUDIENCE, ISSUER

ACCESS_TTL = timedelta(minutes=15)


class BcryptPasswordHasher:
    def __init__(self, rounds: int = 12) -> None:
        self._rounds = rounds
        # Kullanıcı yokken de aynı maliyette doğrulama yapmak için (zamanlama sızıntısı olmasın).
        self._dummy = bcrypt.hashpw(b"dummy-password-0", bcrypt.gensalt(rounds))

    def hash(self, password: str) -> str:
        return bcrypt.hashpw(password.encode(), bcrypt.gensalt(self._rounds)).decode()

    def verify(self, password: str, password_hash: str | None) -> bool:
        candidate = password.encode()
        if len(candidate) > 72:
            candidate = candidate[:72]  # bcrypt sınırı; politika zaten 72 baytı aşmaya izin vermez
        if password_hash is None:
            bcrypt.checkpw(candidate, self._dummy)
            return False
        try:
            return bcrypt.checkpw(candidate, password_hash.encode())
        except ValueError:
            return False


class RsaTokenIssuer:
    def __init__(self, private_key: str, kid: str) -> None:
        self._key = private_key
        self._kid = kid

    def issue(self, user: User) -> AccessToken:
        now = datetime.now(UTC)
        claims = {
            "sub": str(user.id),
            "role": str(user.role),
            "team_id": str(user.team_id) if user.team_id else None,
            "iss": ISSUER,
            "aud": AUDIENCE,
            "iat": now,
            "exp": now + ACCESS_TTL,
            "jti": str(uuid.uuid4()),
        }
        token = jwt.encode(claims, self._key, algorithm=ALGORITHM, headers={"kid": self._kid})
        return AccessToken(token=token, expires_in=int(ACCESS_TTL.total_seconds()))
