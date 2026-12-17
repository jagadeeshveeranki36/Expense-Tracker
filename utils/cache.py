"""Redis caching layer with retry backoff and thread-safe in-memory fallback."""

import json
import os
import sys
import threading
import time
from typing import Any, Optional

from flask import current_app, has_app_context

try:
    import redis as redis_lib
except ImportError:  # pragma: no cover
    redis_lib = None  # type: ignore[assignment]

REDIS_BACKOFF_SECONDS = 30.0


class CacheStore:
    """Short-TTL JSON cache supporting Redis with seamless in-memory fallback."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._mem: dict[str, tuple[float, str]] = {}
        self._redis_clients: dict[str, Any] = {}
        self._redis_retry_after: dict[str, float] = {}

    def _get_redis(self) -> Optional[Any]:
        if not has_app_context():
            return None
        url = (current_app.config.get('REDIS_URL') or '').strip()
        if not url or redis_lib is None:
            return None

        now = time.time()
        with self._lock:
            retry_at = self._redis_retry_after.get(url, 0.0)
            if retry_at > now:
                return None
            client = self._redis_clients.get(url)

        if client is None:
            try:
                client = redis_lib.Redis.from_url(url, decode_responses=True, socket_connect_timeout=1)
                client.ping()
                with self._lock:
                    self._redis_clients[url] = client
                    self._redis_retry_after.pop(url, None)
            except Exception:
                with self._lock:
                    self._redis_retry_after[url] = time.time() + REDIS_BACKOFF_SECONDS
                return None
        return client

    def _mark_redis_failed(self, url: str) -> None:
        with self._lock:
            self._redis_clients.pop(url, None)
            self._redis_retry_after[url] = time.time() + REDIS_BACKOFF_SECONDS

    def _allow_memory_fallback(self) -> bool:
        """Disables process-local RAM caching under multi-worker Gunicorn when Redis is unavailable."""
        if has_app_context() and current_app.config.get('TESTING'):
            return True
        if has_app_context() and current_app.config.get('ALLOW_UNSHARED_MEMORY_CACHE'):
            return True
        if 'gunicorn' in sys.modules or os.environ.get('SERVER_SOFTWARE', '').lower().startswith('gunicorn'):
            return False
        try:
            if int(os.environ.get('WEB_CONCURRENCY', '1') or '1') > 1:
                return False
        except ValueError:
            pass
        return True

    def get_json(self, key: str) -> Optional[Any]:
        client = self._get_redis()
        if client is not None:
            try:
                raw = client.get(key)
                return json.loads(raw) if raw is not None else None
            except Exception:
                if has_app_context():
                    self._mark_redis_failed((current_app.config.get('REDIS_URL') or '').strip())

        if not self._allow_memory_fallback():
            return None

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
                if has_app_context():
                    self._mark_redis_failed((current_app.config.get('REDIS_URL') or '').strip())

        if not self._allow_memory_fallback():
            return

        with self._lock:
            self._mem[key] = (time.time() + ttl, payload)

    def delete_key(self, key: str) -> None:
        client = self._get_redis()
        if client is not None:
            try:
                client.delete(key)
            except Exception:
                if has_app_context():
                    self._mark_redis_failed((current_app.config.get('REDIS_URL') or '').strip())

        with self._lock:
            self._mem.pop(key, None)

    def delete_prefix(self, prefix: str) -> None:
        client = self._get_redis()
        if client is not None:
            try:
                keys = list(client.scan_iter(match=f"{prefix}*"))
                if keys:
                    client.delete(*keys)
            except Exception:
                if has_app_context():
                    self._mark_redis_failed((current_app.config.get('REDIS_URL') or '').strip())

        with self._lock:
            doomed = [k for k in self._mem if k.startswith(prefix)]
            for k in doomed:
                self._mem.pop(k, None)

    def clear_all(self) -> None:
        with self._lock:
            self._mem.clear()
            self._redis_clients.clear()
            self._redis_retry_after.clear()


cache_store = CacheStore()


def user_cache_prefix(user_id: int) -> str:
    return f"et:u{user_id}:"


def budget_alert_key(user_id: int, year: int, month: int, category: str) -> str:
    return f"et:alert:u{user_id}:{year}-{month:02d}:{category}"


def invalidate_user_cache(user_id: int) -> None:
    cache_store.delete_prefix(user_cache_prefix(user_id))
