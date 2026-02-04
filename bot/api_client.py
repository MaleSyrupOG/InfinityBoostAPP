"""Shared HTTP client for all bot-to-backend API communication.

Provides a single aiohttp.ClientSession with connection pooling, keepalive,
and proper lifecycle management. All cog API calls route through this session.
"""

import aiohttp
import logging

logger = logging.getLogger(__name__)


class BackendAPIClient:
    """Shared HTTP client that holds a single aiohttp.ClientSession.

    Created during bot setup_hook, closed during bot close.
    Access the session via self.bot.api_client.session in cogs.
    """

    def __init__(self, base_url: str, bot_api_key: str) -> None:
        self.base_url = base_url
        self.bot_api_key = bot_api_key
        self._session: aiohttp.ClientSession | None = None

    async def start(self) -> None:
        """Create the shared aiohttp session. Call once in setup_hook."""
        self._session = aiohttp.ClientSession(
            base_url=self.base_url,
            headers={"X-Bot-Key": self.bot_api_key},
            timeout=aiohttp.ClientTimeout(total=15),
        )
        logger.info("Backend API client session started (base_url=%s)", self.base_url)

    async def close(self) -> None:
        """Close the shared session. Call once in bot close."""
        if self._session is not None and not self._session.closed:
            await self._session.close()
            logger.info("Backend API client session closed")

    @property
    def session(self) -> aiohttp.ClientSession:
        """Return the live session, or raise if not started."""
        if self._session is None or self._session.closed:
            raise RuntimeError(
                "API client session not started -- call start() in setup_hook"
            )
        return self._session
