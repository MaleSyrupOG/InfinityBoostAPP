import redis.asyncio as redis
from redis.asyncio.retry import Retry
from redis.backoff import ExponentialBackoff
from redis.exceptions import ConnectionError
from app.config import get_settings


def _create_client():
    """Create a Redis client from current settings.

    Called lazily on first access so that test conftest patches to
    ``REDIS_URL`` (via settings override) are picked up even when
    ``app.redis`` is imported before the test harness runs.
    """
    return redis.from_url(
        get_settings().redis_url,
        encoding="utf-8",
        decode_responses=True,
        # Whoever waits for a page reads soon that it cannot be now (errors.py). By itself the client tries for ten seconds, or for ever.
        # What did not answer in time is not asked again: it may have been done, and a session is taken only once (services/auth.py)
        socket_connect_timeout=2,
        socket_timeout=3,
        retry=Retry(ExponentialBackoff(cap=0.5, base=0.1), 2, supported_errors=(ConnectionError,)),
    )


class _LazyRedis:
    """Proxy that creates the real client on first attribute access."""

    def __init__(self):
        self._client = None

    def _ensure(self):
        if self._client is None:
            self._client = _create_client()
        return self._client

    def __getattr__(self, name):
        return getattr(self._ensure(), name)


redis_client = _LazyRedis()


async def get_redis():
    """Dependency to get Redis client."""
    return redis_client


async def close_redis():
    """Close Redis connection."""
    if redis_client._client is not None:
        await redis_client._client.close()
