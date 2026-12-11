"""Redis caching layer with automatic thread-safe in-memory fallback for dev/tests."""

import json
import threading
import time
from typing import Any, Optional

from flask import current_app, has_app_context

try:
    import redis as redis_lib
except ImportError:  # pragma: no cover
    redis_lib = None  # type: ignore[assignment]


class CacheStore:
    """Short-TTL JSON cache supporting Redis with seamless in-memory fallback."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._mem: dict[str, tuple[float, str]] = {}
        self._redis_clients: dict[str, Any] = {}

    def _get_redis(self) -> Optional[Any]:
        if not has_app_context():
            return None
        url = (current_app.config.get('REDIS_URL') or '').strip()
        if not url or redis_lib is None:
            return None
        client = self._redis_clients.get(url)
        if client is None:
            try:
                client = redis_lib.Redis.from_url(url, decode_responses=True, socket_connect_timeout=1)
                client.ping()
                self._redis_clients[url] = client
            except Exception:
                return None
        return client

    def get_json(self, key: str) -> Optional[Any]:
        client = self._get_redis()
        if client is not None:
            try:
                raw = client.get(key)
                return json.loads(raw) if raw is not None else None
            except Exception:
                pass

        now = time.time()
        with self._lock:
            entry = self._mem.get(key)
            if not entry:
                return None
            expires_at, raw = entry
            if now >= expires_at:
                self._mem.pop(key, None)
                return None
            return json.loads(raw)

    def set_json(self, key: str, value: Any, ttl_seconds: Optional[int] = None) -> None:
        if ttl_seconds is None and has_app_context():
            ttl_seconds = int(current_app.config.get('CACHE_DEFAULT_TTL', 60))
        ttl = max(int(ttl_seconds or 60), 1)
        payload = json.dumps(value)

        client = self._get_redis()
        if client is not None:
            try:
                client.setex(key, ttl, payload)
                return
            except Exception:
                pass

        with self._lock:
            self._mem[key] = (time.time() + ttl, payload)

    def delete_prefix(self, prefix: str) -> None:
        client = self._get_redis()
        if client is not None:
            try:
                keys = list(client.scan_iter(match=f"{prefix}*"))
                if keys:
                    client.delete(*keys)
            except Exception:
                pass

        with self._lock:
            doomed = [k for k in self._mem if k.startswith(prefix)]
            for k in doomed:
                self._mem.pop(k, None)

    def clear_all(self) -> None:
        with self._lock:
            self._mem.clear()


cache_store = CacheStore()


def user_cache_prefix(user_id: int) -> str:
    return f"et:u{user_id}:"


def invalidate_user_cache(user_id: int) -> None:
    cache_store.delete_prefix(user_cache_prefix(user_id))
