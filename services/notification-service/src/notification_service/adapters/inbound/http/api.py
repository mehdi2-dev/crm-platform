"""Bildirim REST uçları (rest.md §3) ve WebSocket (`/ws`, ADR-0016)."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool

from crm_common.context import user_id_var
from crm_common.http import AppError
from crm_common.jwt import TokenError
from notification_service.adapters.outbound.delivery import channel
from notification_service.application.use_cases import as_message

logger = logging.getLogger(__name__)
router = APIRouter()
AUTH_TIMEOUT = 5.0
PING_INTERVAL = 30.0
CLOSE_POLICY = 1008
CLOSE_TOKEN_EXPIRED = 4401


def current_user(request: Request) -> uuid.UUID:
    """Yalnızca imza ve claim'ler doğrulanır; bildirimler her zaman kişinin kendisine aittir."""
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise AppError(401, "authentication_required", "Oturum açmanız gerekiyor.")
    try:
        claims = request.app.state.container.verifier.verify(token.strip())
    except TokenError as exc:
        raise AppError(401, exc.code, "Oturum geçersiz veya süresi dolmuş.") from exc
    user_id_var.set(str(claims.user_id))
    return claims.user_id


User = Annotated[uuid.UUID, Depends(current_user)]


@router.get("/api/v1/notifications", tags=["notifications"])
def list_notifications(
    request: Request,
    user: User,
    unread_only: bool = False,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
):
    with request.app.state.container.store() as store:
        items, total = store.list(user, unread_only, page, page_size)
    return {
        "items": [as_message(n) for n in items],
        "page": page,
        "page_size": page_size,
        "total": total,
    }


@router.get("/api/v1/notifications/unread-count", tags=["notifications"])
def unread_count(request: Request, user: User):
    with request.app.state.container.store() as store:
        return {"count": store.unread_count(user)}


@router.post(
    "/api/v1/notifications/{notification_id}/read", status_code=204, tags=["notifications"]
)
def mark_read(notification_id: uuid.UUID, request: Request, user: User) -> Response:
    with request.app.state.container.store(commit=True) as store:
        if not store.mark_read(user, notification_id, datetime.now(UTC)):
            raise AppError(404, "resource_not_found", "Bildirim bulunamadı.")
    return Response(status_code=204)


@router.post("/api/v1/notifications/read-all", status_code=204, tags=["notifications"])
def mark_all_read(request: Request, user: User) -> Response:
    with request.app.state.container.store(commit=True) as store:
        store.mark_all_read(user, datetime.now(UTC))
    return Response(status_code=204)


@router.websocket("/ws")
async def notifications_socket(websocket: WebSocket) -> None:
    """Protokol: bağlantıdan sonra 5 sn içinde `{"type":"auth","token":...}`; token URL'de
    taşınmaz. Başarıda `auth_ok`; token süresi dolunca 4401 ile kapanır, 30 sn'de bir ping."""
    container = websocket.app.state.container
    origin = websocket.headers.get("origin")
    if container.allowed_origins and origin not in container.allowed_origins:
        await websocket.close(code=CLOSE_POLICY)
        return
    await websocket.accept()
    try:
        first = await asyncio.wait_for(websocket.receive_json(), timeout=AUTH_TIMEOUT)
        if not isinstance(first, dict) or first.get("type") != "auth":
            raise ValueError("auth bekleniyordu")
        claims = container.verifier.verify(str(first.get("token", "")))
    except (TimeoutError, ValueError, TokenError, WebSocketDisconnect, json.JSONDecodeError):
        with contextlib.suppress(RuntimeError):
            await websocket.close(code=CLOSE_POLICY)
        return

    def count() -> int:
        with container.store() as store:
            return store.unread_count(claims.user_id)

    await websocket.send_json({"type": "auth_ok", "unread_count": await run_in_threadpool(count)})
    pubsub = container.async_redis.pubsub()
    await pubsub.subscribe(channel(claims.user_id))

    async def forward() -> None:
        async for message in pubsub.listen():
            if message.get("type") == "message":
                await websocket.send_text(
                    message["data"].decode()
                    if isinstance(message["data"], bytes)
                    else message["data"]
                )

    async def keepalive() -> None:
        while True:
            await asyncio.sleep(PING_INTERVAL)
            await websocket.send_json({"type": "ping"})

    async def expiry() -> None:
        remaining = (
            (claims.expires_at - datetime.now(UTC)).total_seconds() if claims.expires_at else None
        )
        if remaining is not None:
            await asyncio.sleep(max(remaining, 0))
            await websocket.close(code=CLOSE_TOKEN_EXPIRED)

    async def drain() -> None:
        while True:  # istemci mesajları yok sayılır; kapanışı fark etmek için okunur
            await websocket.receive_text()

    tasks = [asyncio.create_task(c()) for c in (forward, keepalive, expiry, drain)]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in tasks:
            task.cancel()
        with contextlib.suppress(Exception):
            await pubsub.unsubscribe()
            await pubsub.aclose()
