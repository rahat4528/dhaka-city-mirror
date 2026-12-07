"""PostgreSQL + PostGIS + TimescaleDB and Redis connection helpers.

Uses real PostGIS and Redis whenever reachable (e.g. inside Docker Compose).
Gracefully exposes availability flags so offline/local verification modes can
serve identical vector tiles and cached state from /data/seed and /data/cache
when ALLOW_LOCAL_FALLBACK=true.
"""

from __future__ import annotations

import json
import logging
import os
import socket
from contextlib import contextmanager
from typing import Any, Generator
from urllib.parse import urlparse

import psycopg
import redis

from config.settings import get_settings

logger = logging.getLogger(__name__)

_DB_AVAILABLE: bool | None = None
_REDIS_AVAILABLE: bool | None = None
_DOCKER_ONLY_HOSTS = {"db", "redis"}


def _host_reachable_fast(url: str, default_port: int) -> bool:
    """Fast TCP probe (<0.2s) avoiding multi-second Windows NetBIOS/DNS stalls for Docker hostnames."""
    try:
        parsed = urlparse(url)
        host = parsed.hostname or "localhost"
        port = parsed.port or default_port
        if host in _DOCKER_ONLY_HOSTS and not os.path.exists("/.dockerenv"):
            return False
        with socket.create_connection((host, port), timeout=0.25):
            return True
    except OSError:
        return False


def check_db_available(force: bool = False) -> bool:
    """Return True if PostgreSQL + PostGIS is reachable."""
    global _DB_AVAILABLE
    if _DB_AVAILABLE is not None and not force:
        return _DB_AVAILABLE
    settings = get_settings()
    if not _host_reachable_fast(settings.database_url, settings.postgres_port):
        _DB_AVAILABLE = False
        return False
    try:
        with psycopg.connect(settings.database_url, connect_timeout=1) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
        _DB_AVAILABLE = True
    except Exception as exc:
        logger.info("PostgreSQL not reachable locally (%s); local fallback=%s", exc, settings.allow_local_fallback)
        _DB_AVAILABLE = False
    return _DB_AVAILABLE


def check_redis_available(force: bool = False) -> bool:
    """Return True if Redis is reachable."""
    global _REDIS_AVAILABLE
    if _REDIS_AVAILABLE is not None and not force:
        return _REDIS_AVAILABLE
    settings = get_settings()
    if not _host_reachable_fast(settings.redis_url, settings.redis_port):
        _REDIS_AVAILABLE = False
        return False
    try:
        client = redis.Redis.from_url(settings.redis_url, socket_connect_timeout=1, decode_responses=True)
        client.ping()
        _REDIS_AVAILABLE = True
    except Exception as exc:
        logger.info("Redis not reachable locally (%s); local fallback=%s", exc, settings.allow_local_fallback)
        _REDIS_AVAILABLE = False
    return _REDIS_AVAILABLE


@contextmanager
def get_db_conn() -> Generator[psycopg.Connection, None, None]:
    """Yield a psycopg3 connection to PostGIS/TimescaleDB."""
    settings = get_settings()
    conn = psycopg.connect(settings.database_url, connect_timeout=5)
    try:
        yield conn
    finally:
        conn.close()


def get_redis_client() -> redis.Redis | None:
    """Return Redis client if reachable, else None when fallback is enabled."""
    if not check_redis_available():
        return None
    settings = get_settings()
    return redis.Redis.from_url(settings.redis_url, socket_connect_timeout=2, decode_responses=True)


def set_live_state_redis(payload: dict[str, Any]) -> bool:
    """Persist live twin state JSON in Redis if connected."""
    client = get_redis_client()
    if client is None:
        return False
    settings = get_settings()
    try:
        client.set(settings.redis_live_state_key, json.dumps(payload))
        return True
    except Exception as exc:
        logger.warning("Failed writing live state to Redis: %s", exc)
        return False


def get_live_state_redis() -> dict[str, Any] | None:
    """Read live twin state JSON from Redis if available."""
    client = get_redis_client()
    if client is None:
        return None
    settings = get_settings()
    try:
        raw = client.get(settings.redis_live_state_key)
        return json.loads(raw) if raw else None
    except Exception as exc:
        logger.warning("Failed reading live state from Redis: %s", exc)
        return None
