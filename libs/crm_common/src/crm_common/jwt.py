"""JWT RS256 doğrulama (ADR-0004). Tüm servisler yalnızca public key ile doğrular;
token'ı yalnızca CRM imzalar. Rotasyon için birden fazla public key `kid` ile yüklenebilir."""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import jwt

ISSUER = "crm"
AUDIENCE = "crm-platform"
ALGORITHM = "RS256"


class TokenError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code  # invalid_token | token_expired


@dataclass(frozen=True, slots=True)
class TokenClaims:
    user_id: uuid.UUID
    role: str
    team_id: uuid.UUID | None
    jti: str
    expires_at: datetime | None = None


def load_public_keys(paths: str) -> dict[str, str]:
    """`kid=yol` çiftlerini virgülle ayrılmış olarak okur; ör. `k1=/run/secrets/jwt_public.pem`."""
    keys: dict[str, str] = {}
    for item in filter(None, (p.strip() for p in paths.split(","))):
        kid, _, path = item.partition("=")
        keys[kid] = Path(path).read_text()
    return keys


class TokenVerifier:
    def __init__(self, public_keys: Mapping[str, str]) -> None:
        if not public_keys:
            raise ValueError("En az bir public key gerekli")
        self._keys = dict(public_keys)

    def verify(self, token: str) -> TokenClaims:
        try:
            kid = jwt.get_unverified_header(token).get("kid")
            key = self._keys.get(kid or "")
            if key is None:
                raise TokenError("invalid_token")
            data = jwt.decode(
                token,
                key,
                algorithms=[ALGORITHM],
                audience=AUDIENCE,
                issuer=ISSUER,
                options={"require": ["sub", "role", "exp", "iat", "jti", "iss", "aud"]},
            )
            team = data.get("team_id")
            return TokenClaims(
                user_id=uuid.UUID(data["sub"]),
                role=str(data["role"]),
                team_id=uuid.UUID(team) if team else None,
                jti=str(data["jti"]),
                expires_at=datetime.fromtimestamp(int(data["exp"]), UTC),
            )
        except jwt.ExpiredSignatureError as exc:
            raise TokenError("token_expired") from exc
        except (jwt.PyJWTError, ValueError, KeyError) as exc:
            raise TokenError("invalid_token") from exc
