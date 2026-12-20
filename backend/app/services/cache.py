from __future__ import annotations

import json
import time
from typing import Any

from app.config import get_settings


class MemoryCache:
    def __init__(self) -> None:
        self._store: dict[str, tuple[float | None, str]] = {}

    def _purge(self, key: str) -> None:
        item = self._store.get(key)
        if not item:
            return
        expires_at, _ = item
        if expires_at is not None and expires_at < time.time():
            self._store.pop(key, None)

    async def get(self, key: str) -> str | None:
        self._purge(key)
        item = self._store.get(key)
        return item[1] if item else None

    async def set(self, key: str, value: str, ttl: int | None = None) -> None:
        expires_at = time.time() + ttl if ttl else None
        self._store[key] = (expires_at, value)

    async def delete(self, key: str) -> None:
        self._store.pop(key, None)

    async def delete_prefix(self, prefix: str) -> None:
        for key in list(self._store):
            if key.startswith(prefix):
                self._store.pop(key, None)

    async def incr_with_ttl(self, key: str, ttl: int) -> int:
        self._purge(key)
        current = int((await self.get(key)) or "0") + 1
        existing = self._store.get(key)
        expires_at = existing[0] if existing else time.time() + ttl
        self._store[key] = (expires_at, str(current))
        return current

    async def sadd(self, key: str, value: str, ttl: int | None = None) -> None:
        raw = await self.get(key)
        items = set(json.loads(raw)) if raw else set()
        items.add(value)
        await self.set(key, json.dumps(sorted(items, key=int)), ttl)

    async def smembers(self, key: str) -> list[str]:
        raw = await self.get(key)
        return json.loads(raw) if raw else []


class RedisCache:
    def __init__(self, client: Any) -> None:
        self.client = client

    async def get(self, key: str) -> str | None:
        value = await self.client.get(key)
        if value is None:
            return None
        return value.decode() if isinstance(value, bytes) else str(value)

    async def set(self, key: str, value: str, ttl: int | None = None) -> None:
        if ttl:
            await self.client.set(key, value, ex=ttl)
        else:
            await self.client.set(key, value)

    async def delete(self, key: str) -> None:
        await self.client.delete(key)

    async def delete_prefix(self, prefix: str) -> None:
        keys = [key async for key in self.client.scan_iter(match=f"{prefix}*")]
        if keys:
            await self.client.delete(*keys)

    async def incr_with_ttl(self, key: str, ttl: int) -> int:
        value = await self.client.incr(key)
        if value == 1:
            await self.client.expire(key, ttl)
        return int(value)

    async def sadd(self, key: str, value: str, ttl: int | None = None) -> None:
        await self.client.sadd(key, value)
        if ttl:
            await self.client.expire(key, ttl)

    async def smembers(self, key: str) -> list[str]:
        values = await self.client.smembers(key)
        decoded = [item.decode() if isinstance(item, bytes) else str(item) for item in values]
        return sorted(decoded, key=int)


class UpstashRestCache:
    def __init__(self, url: str, token: str, client: Any | None = None) -> None:
        self.url = url.rstrip("/")
        self.token = token
        self.client = client

    async def _client(self) -> Any:
        if self.client is None:
            import httpx

            self.client = httpx.AsyncClient(timeout=5.0)
        return self.client

    async def _command(self, *args: Any) -> Any:
        client = await self._client()
        response = await client.post(
            self.url,
            headers={"Authorization": f"Bearer {self.token}"},
            json=list(args),
        )
        response.raise_for_status()
        body = response.json()
        if body.get("error"):
            raise RuntimeError(str(body["error"]))
        return body.get("result")

    async def ping(self) -> None:
        result = await self._command("PING")
        if str(result).upper() != "PONG":
            raise RuntimeError("Upstash ping failed")

    async def get(self, key: str) -> str | None:
        value = await self._command("GET", key)
        if value is None:
            return None
        return str(value)

    async def set(self, key: str, value: str, ttl: int | None = None) -> None:
        if ttl:
            await self._command("SET", key, value, "EX", ttl)
        else:
            await self._command("SET", key, value)

    async def delete(self, key: str) -> None:
        await self._command("DEL", key)

    async def delete_prefix(self, prefix: str) -> None:
        cursor = "0"
        keys: list[str] = []
        while True:
            result = await self._command("SCAN", cursor, "MATCH", f"{prefix}*", "COUNT", 100)
            cursor = str(result[0])
            keys.extend(str(item) for item in (result[1] or []))
            if cursor == "0":
                break
        if keys:
            await self._command("DEL", *keys)

    async def incr_with_ttl(self, key: str, ttl: int) -> int:
        value = int(await self._command("INCR", key))
        if value == 1:
            await self._command("EXPIRE", key, ttl)
        return value

    async def sadd(self, key: str, value: str, ttl: int | None = None) -> None:
        await self._command("SADD", key, value)
        if ttl:
            await self._command("EXPIRE", key, ttl)

    async def smembers(self, key: str) -> list[str]:
        values = await self._command("SMEMBERS", key) or []
        return sorted((str(item) for item in values), key=int)


class SafeCache:
    def __init__(self, primary: MemoryCache | RedisCache, fallback: MemoryCache) -> None:
        self.primary = primary
        self.fallback = fallback

    async def _call(self, method: str, *args: Any, **kwargs: Any) -> Any:
        try:
            return await getattr(self.primary, method)(*args, **kwargs)
        except Exception:
            return await getattr(self.fallback, method)(*args, **kwargs)

    async def get(self, key: str) -> str | None:
        return await self._call("get", key)

    async def set(self, key: str, value: str, ttl: int | None = None) -> None:
        await self._call("set", key, value, ttl)

    async def delete(self, key: str) -> None:
        await self._call("delete", key)

    async def delete_prefix(self, prefix: str) -> None:
        await self._call("delete_prefix", prefix)

    async def incr_with_ttl(self, key: str, ttl: int) -> int:
        return await self._call("incr_with_ttl", key, ttl)

    async def sadd(self, key: str, value: str, ttl: int | None = None) -> None:
        await self._call("sadd", key, value, ttl)

    async def smembers(self, key: str) -> list[str]:
        return await self._call("smembers", key)


_cache: MemoryCache | SafeCache | None = None
_cache_kind = "memory"


def cache_kind() -> str:
    return _cache_kind


async def get_cache() -> MemoryCache | SafeCache:
    global _cache, _cache_kind
    if _cache is not None:
        return _cache

    settings = get_settings()
    fallback = MemoryCache()
    if settings.uses_upstash:
        try:
            upstash = UpstashRestCache(
                settings.upstash_redis_rest_url or "",
                settings.upstash_redis_rest_token or "",
            )
            await upstash.ping()
            _cache = SafeCache(upstash, fallback)
            _cache_kind = "upstash"
            return _cache
        except Exception:
            pass

    if settings.redis_url:
        try:
            from redis.asyncio import Redis

            client = Redis.from_url(settings.redis_url, decode_responses=False)
            await client.ping()
            _cache = SafeCache(RedisCache(client), fallback)
            _cache_kind = "redis"
            return _cache
        except Exception:
            pass

    _cache = fallback
    _cache_kind = "memory"
    return _cache


async def cache_get_json(key: str) -> Any | None:
    cache = await get_cache()
    raw = await cache.get(key)
    return json.loads(raw) if raw else None


async def cache_set_json(key: str, value: Any, ttl: int) -> None:
    cache = await get_cache()
    await cache.set(key, json.dumps(value, default=str), ttl)
