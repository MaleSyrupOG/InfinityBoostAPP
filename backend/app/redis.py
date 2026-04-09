import redis.asyncio as redis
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
