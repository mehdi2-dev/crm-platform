"""Redis adaptörleri: cache ve giriş deneme sınırı. Hepsi fail-open (ADR-0023)."""

from __future__ import annotations

import contextlib
import json
import logging
import uuid
from typing import Any

import redis

from crm.shared.domain.access import Role
from crm.shared.domain.errors import TooManyAttempts

logger = logging.getLogger(__name__)


def make_client(url: str) -> redis.Redis:
    return redis.Redis.from_url(url, socket_timeout=0.5, socket_connect_timeout=0.5)


class RedisCache:
    def __init__(self, client: redis.Redis) -> None:
        self._r = client

    def get(self, key: str) -> Any | None:
        try:
            raw = self._r.get(key)
        except redis.RedisError:
            logger.warning("Redis okunamadı, DB'ye düşülüyor", extra={"key": key})
            return None
        return json.loads(raw) if raw is not None else None

    def set(self, key: str, value: Any, ttl_seconds: int) -> None:
        try:
            self._r.set(key, json.dumps(value, default=str), ex=ttl_seconds)
        except redis.RedisError:
            logger.warning("Redis'e yazılamadı", extra={"key": key})

    def incr(self, key: str) -> int | None:
        try:
            return int(self._r.incr(key))
        except redis.RedisError:
            logger.warning("Redis sayacı artırılamadı; TTL ile düşecek", extra={"key": key})
            return None

    def delete(self, *keys: str) -> None:
        if not keys:
            return
        try:
            self._r.delete(*keys)
        except redis.RedisError:
            logger.warning("Redis anahtarı silinemedi; TTL ile düşecek", extra={"keys": keys})


def user_key(user_id: uuid.UUID) -> str:
    return f"crm:user:{user_id}"


def role_key(role: Role | str) -> str:
    return f"crm:role_perms:{role}"


SETTINGS_KEY = "crm:settings"


class RedisAuthCache:
    def __init__(self, cache: RedisCache) -> None:
        self._cache = cache

    def invalidate_user(self, user_id: uuid.UUID) -> None:
        self._cache.delete(user_key(user_id))

    def invalidate_role(self, role: Role) -> None:
        self._cache.delete(role_key(role))

    def invalidate_settings(self) -> None:
        self._cache.delete(SETTINGS_KEY)


class RedisLoginRateLimiter:
    """15 dakikada (e-posta, IP) başına 5 başarısız deneme; sonrası 429."""

    def __init__(
        self, client: redis.Redis, max_failures: int = 5, window_seconds: int = 900
    ) -> None:
        self._r = client
        self._max = max_failures
        self._window = window_seconds

    @staticmethod
    def _key(key: str) -> str:
        return f"crm:login:{key}"

    def check(self, key: str) -> None:
        try:
            count = int(self._r.get(self._key(key)) or 0)
            if count >= self._max:
                ttl = self._r.ttl(self._key(key))
                raise TooManyAttempts(retry_after=max(int(ttl), 1))
        except redis.RedisError:
            logger.warning("Redis kapalı; giriş deneme sınırı devre dışı")

    def record_failure(self, key: str) -> None:
        try:
            pipe = self._r.pipeline()
            pipe.incr(self._key(key))
            pipe.expire(self._key(key), self._window, nx=True)
            pipe.execute()
        except redis.RedisError:
            logger.warning("Redis kapalı; başarısız giriş sayılamadı")

    def reset(self, key: str) -> None:
        with contextlib.suppress(redis.RedisError):
            self._r.delete(self._key(key))


class RedisSaleLock:
    """`SET NX PX` ile kısa ön kilit; sahiplik token'ıyla bırakılır (ADR-0009, ADR-0023).
    Redis'e erişilemezse kilit atlanır: doğruluk DB'deki `FOR UPDATE` ve UNIQUE'ten gelir."""

    _RELEASE = (
        "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) "
        "else return 0 end"
    )

    def __init__(self, client: redis.Redis, ttl_ms: int = 10_000) -> None:
        self._r = client
        self._ttl = ttl_ms

    def acquire(self, key: str) -> str | None:
        token = uuid.uuid4().hex
        try:
            return token if self._r.set(key, token, nx=True, px=self._ttl) else None
        except redis.RedisError:
            logger.warning("Redis kapalı; satış ön kilidi atlandı", extra={"key": key})
            return "fail-open"

    def release(self, key: str, token: str) -> None:
        if token == "fail-open":
            return
        with contextlib.suppress(redis.RedisError):
            self._r.eval(self._RELEASE, 1, key, token)
