"""HTTP kimlik doğrulama: Bearer token → `Actor` (ADR-0004, ADR-0005).

Token imzası public key ile doğrulanır; ardından kullanıcının **güncel** aktifliği, rolü,
ekibi ve rol izinleri cache'ten (Redis, kısa TTL), yoksa DB'den okunur. Pasife alınan
kullanıcının token'ı CRM'de hemen geçersiz olur.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Request

from crm.shared.domain.access import Actor
from crm.shared.domain.errors import Unauthenticated
from crm_common.context import user_id_var
from crm_common.jwt import TokenError, TokenVerifier

ActorProvider = Callable[[uuid.UUID], Actor | None]


def _bearer(request: Request) -> str:
    header = request.headers.get("Authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise Unauthenticated("authentication_required", "Oturum açmanız gerekiyor.")
    return token.strip()


def current_actor(request: Request) -> Actor:
    container = request.app.state.container
    verifier: TokenVerifier = container.token_verifier
    try:
        claims = verifier.verify(_bearer(request))
    except TokenError as exc:
        raise Unauthenticated(exc.code, "Oturum geçersiz veya süresi dolmuş.") from exc
    actor = container.actor_provider(claims.user_id)
    if actor is None:
        raise Unauthenticated("invalid_token", "Kullanıcı bulunamadı veya pasif.")
    user_id_var.set(str(actor.user_id))
    return actor


CurrentActor = Annotated[Actor, Depends(current_actor)]


def require(permission: str) -> Callable[[Actor], Actor]:
    """Endpoint izni: kayda bakılmadan önce kontrol edilir (403, rest.md §1.6)."""

    def dependency(actor: CurrentActor) -> Actor:
        actor.require(permission)
        return actor

    return dependency
