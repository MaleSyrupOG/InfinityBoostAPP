"""Bounded rate limiting and login attempt tracking middleware.

Replaces the unbounded defaultdict-based implementations with capped
dictionaries, TTL-based eviction, and periodic cleanup tasks.  All
timestamps use ``time.monotonic()`` to avoid clock-skew from NTP
adjustments.
"""

from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import logging
import math
import secrets
import time
from collections import Counter
from functools import lru_cache
from typing import Callable

from fastapi import HTTPException, params
from fastapi.routing import APIRoute
from starlette.datastructures import Headers
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import HTTPConnection, Request
from starlette.responses import Response
from starlette.routing import Match
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import get_settings
from app.errors import as_answer

logger = logging.getLogger("app")

# Trusted proxy CIDR ranges (Docker internal, loopback).
# X-Forwarded-For is only honoured when the direct peer IP falls within
# one of these ranges; otherwise the peer IP is used directly to prevent
# spoofing by external clients.
_TRUSTED_PROXY_NETS = [
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("::1/128"),
]


# Where Cloudflare calls from: https://www.cloudflare.com/ips, read in December 2026.
_CLOUDFLARE_NETS = [ipaddress.ip_network(net) for net in (
    "173.245.48.0/20", "103.21.244.0/22", "103.22.200.0/22", "103.31.4.0/22", "141.101.64.0/18", "108.162.192.0/18", "190.93.240.0/20",
    "188.114.96.0/20", "197.234.240.0/22", "198.41.128.0/17", "162.158.0.0/15", "104.16.0.0/13", "104.24.0.0/14", "172.64.0.0/13",
    "131.0.72.0/22", "2400:cb00::/32", "2606:4700::/32", "2803:f800::/32", "2405:b500::/32", "2405:8100::/32", "2a06:98c0::/29",
    "2c0f:f248::/32",
)]


def _is_in(ip_str: str, networks: list) -> bool:
    try:
        addr = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    return any(addr in net for net in networks)


def _is_trusted_proxy(ip_str: str) -> bool:
    """Return True if *ip_str* belongs to a known proxy network."""
    return _is_in(ip_str, _TRUSTED_PROXY_NETS)


def _address(text: str) -> str | None:
    """An address as it is always written, or None if this is something else. One of IPv4 can come as "::ffff:203.0.113.5"."""
    try:
        address = ipaddress.ip_address(text)
    except ValueError:
        return None
    if getattr(address, "scope_id", None):  # "fe80::1%" and a name: only of the network of who wrote it
        return None
    return str(getattr(address, "ipv4_mapped", None) or address)


def _forget_the_oldest(table: dict, most: int) -> None:
    """A table with the last ones that came at its end. With no room, it forgets the ones that came longest ago, and nobody new is left out."""
    while len(table) > most:
        del table[next(iter(table))]


def _add(table: dict[str, list[float]], who: str, window: float, most: int) -> float:
    """One more request of *who* in a table of the last ones of each, and when it was. Whoever has none in this window goes out."""
    now = time.monotonic()
    cutoff = now - window
    table[who] = [*(t for t in table.pop(who, ()) if t > cutoff), now]  # it goes to the end, so the old ones are at the beginning
    while max(table[first := next(iter(table))], default=cutoff) <= cutoff:
        del table[first]
    _forget_the_oldest(table, most)
    return now


# ---------------------------------------------------------------------------
# RouteRateLimiter  (FastAPI dependency, not middleware)
# ---------------------------------------------------------------------------


class RouteRateLimiter:
    """Per-route, per-IP rate limiter usable as a FastAPI dependency.

    Usage::

        _auth_limiter = RouteRateLimiter(requests_per_minute=10)

        @router.post("/login")
        async def login(... , _rl=Depends(_auth_limiter)):
            ...

    Each instance maintains its own counter dict so different routes can
    have independent limits.  Over ``max_entries`` it forgets whoever asked
    longest ago.
    """

    _WINDOW: float = 60.0

    def __init__(self, requests_per_minute: int, max_entries: int = 10_000) -> None:
        self.limit = requests_per_minute
        self.max_entries = max_entries
        self._hits: dict[str, list[float]] = {}

    async def __call__(self, request: Request) -> None:
        self.take(counted_as(request))

    def take(self, who: str) -> None:
        """One more request of *who*, or 429. For the bot, which is one address, a route says whose command it is."""
        if self.seconds_to_wait(who):
            raise HTTPException(status_code=429, detail="Rate limit exceeded")
        self.count(who)

    def seconds_to_wait(self, who: str, limit: int | None = None) -> int:
        """0 if *who* can make one more request now. `limit`: theirs, if each one has its own."""
        limit = limit or self.limit
        cutoff = time.monotonic() - self._WINDOW
        recent = [t for t in self._hits.get(who, []) if t > cutoff]
        # With a limit that was lowered there can be more than it takes, and not only the first one has to go by.
        return max(1, math.ceil(recent[-limit] - cutoff)) if len(recent) >= limit else 0

    def count(self, who: str) -> None:
        """One more request of *who*."""
        _add(self._hits, who, self._WINDOW, self.max_entries)


@lru_cache
def _say_that_there_may_be_another_proxy() -> None:
    """Once, however many requests come through it."""
    logger.warning(
        "[PROXY] The last address in X-Forwarded-For is private, and there are others before it. If it is of a second proxy of this server, "
        "write how many there are in TRUSTED_PROXY_COUNT in .env, or BEHIND_CLOUDFLARE=true if it is the tunnel of Cloudflare, and run "
        "docker compose up -d backend: until then all their visitors share one limit"
    )


def _extract_client_ip(request: HTTPConnection) -> str:
    """The address of whoever makes this request, which every limit counts by. It is one that they cannot write themselves.

    Each proxy adds to the end of X-Forwarded-For the address that called it, so the ones to believe are the last
    `trusted_proxy_count`: what is before them came with the request. CF-Connecting-IP says who it was when the one that called our
    proxy is Cloudflare, or its tunnel on this same server if `behind_cloudflare` says that there is one. Anybody else could have
    written it. What is not an address counts as if it was not there.
    """
    caller = request.client.host if request.client else "unknown"
    caller = _address(caller) or caller
    if not _is_trusted_proxy(caller):
        return caller
    settings = get_settings()
    # A proxy can add a line of its own instead of following the one that came
    written = [one.strip() for line in request.headers.getlist("X-Forwarded-For") for one in line.split(",") if one.strip()]
    if written:
        caller = _address(written[-min(settings.trusted_proxy_count, len(written))]) or caller
    cf_ip = _address(request.headers.get("CF-Connecting-IP", "").strip())
    if cf_ip and (_is_in(caller, _CLOUDFLARE_NETS) or settings.behind_cloudflare and _is_trusted_proxy(caller)):
        return cf_ip
    if len(written) > settings.trusted_proxy_count and _is_trusted_proxy(caller):
        _say_that_there_may_be_another_proxy()
    return caller


def whose_address(request: HTTPConnection) -> str | None:
    """For the Audit Log: from where a person asks for this. What somebody writes in Discord comes from the container of the bot, and only
    Discord knows where they are."""
    if not request.client or ("X-Bot-Key" in request.headers and "Authorization" not in request.headers):
        return None
    return _extract_client_ip(request)


def counted_as(request: HTTPConnection) -> str:
    """Who makes this request, for whatever counts them. A line or a server with IPv6 has a network for itself (a /64), and each one of its
    addresses would have a limit of its own."""
    address = _extract_client_ip(request)
    return str(ipaddress.ip_network(f"{address}/64", strict=False)) if ":" in address else address


# ---------------------------------------------------------------------------
# The key of the bot
# ---------------------------------------------------------------------------


def is_bot_key(sent: str | None) -> bool:
    """Is this the key of the bot? Also the one of before, while it is being changed. As bytes: compare_digest does not take any other text."""
    settings = get_settings()
    return bool(sent) and any(
        key and secrets.compare_digest(sent.encode(), key.encode()) for key in (settings.bot_api_key, settings.previous_bot_api_key)
    )


def is_the_monitoring(request: HTTPConnection) -> bool:
    """Does it bring the key that reads the numbers of the server? It opens nothing else, and without one in the settings nobody reads them."""
    kind, _, sent = request.headers.get("Authorization", "").partition(" ")
    key = get_settings().metrics_key
    return bool(key) and kind.lower() == "bearer" and secrets.compare_digest(sent.encode(), key.encode())


def verify_bot_key(request: Request) -> bool:
    """For the routes that only the bot uses."""
    if not is_bot_key(request.headers.get("X-Bot-Key")):
        raise HTTPException(status_code=401, detail="Not authenticated")
    return True


# ---------------------------------------------------------------------------
# How much of a request is read
# ---------------------------------------------------------------------------

# The most that somebody writes, with room: a service with all of its options, or the payouts of a week with their orders.
MAX_BODY = 256 * 1024
# A file of 10 MB, and what goes around it. A route that takes less says so itself, once it knows who sends it.
MAX_FILE_BODY = 11 * 1024 * 1024
# How many seconds all of it has to arrive. What somebody writes takes a moment, also with a bad connection. A picture of 10 MB takes three
# minutes and a half at 0.4 Mbit/s, which is what a phone sends where there is no 4G. proxy/Caddyfile waits as long.
BODY_SECONDS, FILE_SECONDS = 30, 5 * 60
# How many files there can be at once, of one address, of one person and of all of them: they are in the memory of the only process.
FILES_PER_ADDRESS, FILES_PER_PERSON, FILES_AT_ONCE = 3, 3, 10
# And how many requests of any kind can be arriving from one address. The heaviest page of the web opens 14 at once, and they bring nothing:
# it sends something when somebody presses a button, and that arrives in a moment. So it is enough for everybody in a house or an office.
ARRIVING_PER_ADDRESS = 20
# What the form of a file has inside: the file, and the few texts that go with it. The longest one has 500 letters, and somebody who writes
# more hears it from its route. Every form is read with this (main.py), and a route that needs more says it here.
IN_A_FORM = {"max_files": 1, "max_fields": 3, "max_part_size": 16 * 1024}
# What a request says that it brings is short: the longest is the one of a form, with the mark that its parts end with.
LONGEST_KIND = 300


class BodyLimit:
    """How much of a request is read, for how long, and whose it has to be. The body is read and looked at before the route asks who sends
    it, so this comes before: it reads what the request says of itself, and then counts what really comes.

    Only the form of a file in a route that takes one is a file, whatever its size. It comes from somebody who has signed in, or from the bot, and
    only some of them arrive at once. Of anything else, an address has more, and each one counts only until all of it is here.

    It is the last one of the stack. What it raises has to get to the route as it is, and none of the others reads the body.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self._take_a_file: list[APIRoute] | None = None
        # The files that are inside now: all of them by their address (counted_as), and the ones of a person also by who they are
        self.files: Counter[str] = Counter()
        self.files_of: Counter[str] = Counter()
        # And the ones of any kind that have not come whole, by their address
        self.arriving: Counter[str] = Counter()

    def _takes_a_file(self, scope: Scope) -> bool:
        if self._take_a_file is None:
            self._take_a_file = [
                route for route in scope["app"].routes if isinstance(route, APIRoute)
                and any(isinstance(field.field_info, params.File) for field in route.dependant.body_params)
            ]
        return any(route.matches(scope)[0] is Match.FULL for route in self._take_a_file)

    @staticmethod
    def _who_sends(headers: Headers) -> str | None:
        """Of whom is the session, if we signed it and it is not over. Without asking the database: its route looks at the rest."""
        from app.services.auth import decode_token
        kind, _, token = headers.get("Authorization", "").partition(" ")
        try:
            return decode_token(token.strip()).get("sub") if kind.lower() == "bearer" else None
        except HTTPException:
            return None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = Headers(scope=scope)
        kind = headers.get("Content-Type", "").lower()
        is_form = "form-data" in kind
        # Our forms are in UTF-8 and do not say it, as the ones of every browser
        if len(kind) > LONGEST_KIND or is_form and "charset" in kind:
            return await as_answer(HTTPException(400, "We cannot read what was sent. Reload the page and send it again"))(scope, receive, send)
        says = headers.get("Content-Length", "")
        size = int(says[:20]) if says.isdecimal() else None
        is_file = is_form and self._takes_a_file(scope)
        most, seconds, too_large = (
            (MAX_FILE_BODY, FILE_SECONDS, "This file is too large. Choose a smaller one") if is_file
            else (MAX_BODY, BODY_SECONDS, "What you sent is too long. Make it shorter and send it again")
        )
        if size is not None and size > most:
            return await as_answer(HTTPException(413, too_large))(scope, receive, send)
        is_bot = is_bot_key(headers.get("X-Bot-Key"))
        places: list[tuple[Counter[str], str]] = []
        if is_file:
            person = None if is_bot else self._who_sends(headers)
            if not is_bot and not person:
                return await as_answer(HTTPException(401, "Not authenticated"))(scope, receive, send)
            address = counted_as(HTTPConnection(scope))
            # The bot writes for everybody in Discord: it has one address, and is no person
            if self.files.total() >= FILES_AT_ONCE or (
                person and (self.files[address] >= FILES_PER_ADDRESS or self.files_of[person] >= FILES_PER_PERSON)
            ):
                refusal = HTTPException(429, "Too many files are arriving at once. Wait a moment and send it again", {"Retry-After": "10"})
                return await as_answer(refusal)(scope, receive, send)
            places = [(self.files, address), *([(self.files_of, person)] if person else [])]
        arrives: list[tuple[Counter[str], str]] = []
        if not is_bot and (size or "Transfer-Encoding" in headers):  # without one of the two it brings nothing
            address = counted_as(HTTPConnection(scope))
            if self.arriving[address] >= ARRIVING_PER_ADDRESS:
                too_many = "Too many requests are arriving from your network at once. Wait a moment and try again"
                return await as_answer(HTTPException(429, too_many, {"Retry-After": "10"}))(scope, receive, send)
            arrives = [(self.arriving, address)]
        for count, who in (*places, *arrives):
            count[who] += 1
        came, is_whole, ends = 0, False, asyncio.get_running_loop().time() + seconds

        async def counted() -> Message:
            nonlocal came, is_whole
            if is_whole:  # after it only comes that they left, and an answer can take its time
                return await receive()
            try:
                async with asyncio.timeout_at(ends):
                    message = await receive()
            except TimeoutError:
                # The rest of it may never come, so nothing else can come after it either
                raise HTTPException(408, "What you sent took too long to arrive. Look at your connection and send it again", {"Connection": "close"})
            came += len(message.get("body", b""))
            if came > most:
                raise HTTPException(413, too_large)
            is_whole = not message.get("more_body", False)
            if is_whole:
                leave(arrives)
            return message

        def leave(taken: list[tuple[Counter[str], str]]) -> None:
            while taken:
                count, who = taken.pop()
                count[who] -= 1
                if not count[who]:
                    del count[who]

        async def answered(message: Message) -> None:
            leave(places)  # what is left to do after an answer, such as telling the bot, holds no place
            leave(arrives)
            await send(message)

        try:
            await self.app(scope, counted, answered)
        finally:
            leave(places)
            leave(arrives)


# Pre-configured limiters for common tiers.
# These are per-route, per-IP, independent of the global BoundedRateLimiter.
rate_limit_auth = RouteRateLimiter(requests_per_minute=5)
rate_limit_strict = RouteRateLimiter(requests_per_minute=5)
rate_limit_submissions = RouteRateLimiter(requests_per_minute=3)
rate_limit_uploads = RouteRateLimiter(requests_per_minute=10)
# All the files that a dispute takes can go with it, and with a few more the one that is too many hears that, and not to wait.
rate_limit_evidence = RouteRateLimiter(requests_per_minute=30)
rate_limit_orders = RouteRateLimiter(requests_per_minute=5)
rate_limit_advertiser_orders = RouteRateLimiter(requests_per_minute=10)  # they book for many customers
rate_limit_admin_mutations = RouteRateLimiter(requests_per_minute=30)
rate_limit_payment_mutations = RouteRateLimiter(requests_per_minute=10)
# The partners (get_partner in routers/partner.py): each one by its id, and with the number of its row.
rate_limit_partner = RouteRateLimiter(requests_per_minute=60)
# The keys that are good, by their hash: the ones of the database when the API starts, and what Partners and get_partner find out
# later. An address over its limit gets in only with one of them.
good_partner_keys: set[str] = set()


def hash_partner_key(key: str) -> str:
    """How the key of a partner is saved: nobody can read it again."""
    return hashlib.sha256(key.encode()).hexdigest()


# ---------------------------------------------------------------------------
# BoundedRateLimiter
# ---------------------------------------------------------------------------


class BoundedRateLimiter(BaseHTTPMiddleware):
    """Per-IP rate limiter with bounded memory and periodic eviction.

    Parameters
    ----------
    app:
        The ASGI application.
    requests_per_minute:
        Maximum allowed requests per 60-second sliding window.
    max_entries:
        Hard cap on the number of tracked IPs.  When the cap is reached
        whoever asked longest ago is forgotten.
    """

    _WINDOW_SECONDS: float = 60.0
    _SWEEP_INTERVAL: float = 60.0
    _instance: BoundedRateLimiter | None = None

    def __init__(
        self,
        app: object,
        requests_per_minute: int = 60,
        max_entries: int = 50_000,
    ) -> None:
        super().__init__(app)
        self.requests_per_minute = requests_per_minute
        self.max_entries = max_entries
        self.requests: dict[str, list[float]] = {}
        self._cleanup_task: asyncio.Task[None] | None = None
        BoundedRateLimiter._instance = self

    @classmethod
    def get_instance(cls) -> BoundedRateLimiter | None:
        """Return the singleton instance created by ``add_middleware``.

        Returns ``None`` if the middleware stack has not been built yet.
        """
        return cls._instance

    # -- lifecycle -----------------------------------------------------------

    def start_cleanup(self) -> None:
        """Start the periodic eviction background task.

        Must be called during application startup (inside the lifespan
        context manager).
        """
        self._cleanup_task = asyncio.create_task(self._periodic_cleanup())
        logger.info(
            "BoundedRateLimiter cleanup task started "
            "(sweep every %.0fs, max_entries=%d)",
            self._SWEEP_INTERVAL,
            self.max_entries,
        )

    async def stop_cleanup(self) -> None:
        """Cancel the periodic eviction task.

        Must be awaited during application shutdown.
        """
        if self._cleanup_task is not None:
            self._cleanup_task.cancel()
            try:
                await self._cleanup_task
            except asyncio.CancelledError:
                pass
            self._cleanup_task = None
            logger.info("BoundedRateLimiter cleanup task stopped")

    # -- eviction ------------------------------------------------------------

    async def _periodic_cleanup(self) -> None:
        """Run ``_evict_expired`` every ``_SWEEP_INTERVAL`` seconds."""
        while True:
            await asyncio.sleep(self._SWEEP_INTERVAL)
            self._evict_expired()

    def _evict_expired(self) -> None:
        """Remove entries whose timestamps are all older than the window.

        Key collection and deletion happen in the same synchronous call
        to avoid ``RuntimeError: dictionary changed size during iteration``.
        """
        cutoff = time.monotonic() - self._WINDOW_SECONDS
        stale_keys = [
            ip
            for ip, timestamps in self.requests.items()
            if all(t <= cutoff for t in timestamps)
        ]
        for ip in stale_keys:
            del self.requests[ip]
        if stale_keys:
            logger.debug(
                "BoundedRateLimiter evicted %d stale entries", len(stale_keys)
            )

    # -- dispatch ------------------------------------------------------------

    @staticmethod
    def _is_ours(request: Request) -> bool:
        """The bot and the monitoring have no limit, by the key that they bring. No path is left out: anybody can ask for any of them."""
        return is_bot_key(request.headers.get("X-Bot-Key")) or (request.url.path == "/metrics" and is_the_monitoring(request))

    async def dispatch(
        self, request: Request, call_next: Callable
    ) -> Response:

        if self._is_ours(request):
            return await call_next(request)

        # A partner asks for all its customers from one address, and has a limit of its own. Only its route knows that a key is of
        # somebody (get_partner). A good one does not wait for whoever has the same address. What it sends that does not get to that
        # route is counted once it is answered, for its address and for the key itself, which has the limit of an address for it.
        # Any other request is counted before anything is done for it, like every page, and not at all if its key turns out to be good.
        client_ip = counted_as(request)
        key = request.headers.get("X-Partner-Key") if request.url.path.startswith("/partner/") else None
        key_hash = hash_partner_key(key) if key else None
        if key_hash in good_partner_keys:
            if len(self._recent(key_hash)) >= self.requests_per_minute:
                return self._refusal()
            answer = await call_next(request)
            if not getattr(request.state, "is_partner", False):
                self._count(key_hash)
                if not self._is_over(client_ip):
                    self._count(client_ip)
            return answer
        if self._is_over(client_ip):
            return self._refusal()
        counted_at = self._count(client_ip)
        answer = await call_next(request)
        if getattr(request.state, "is_partner", False) and counted_at in self.requests.get(client_ip, []):
            self.requests[client_ip].remove(counted_at)
        return answer

    @staticmethod
    def _refusal() -> Response:
        return Response(
            content=(
                '{"error":{"type":"rate_limited",'
                '"message":"Rate limit exceeded. Please try again later."},'
                '"detail":"Rate limit exceeded. Please try again later."}'
            ),
            status_code=429,
            media_type="application/json",
            headers={"Retry-After": "60"},
        )

    def _recent(self, who: str) -> list[float]:
        """The requests of an address, or of a key, in the last minute."""
        cutoff = time.monotonic() - self._WINDOW_SECONDS
        return [t for t in self.requests.get(who, []) if t > cutoff]

    def _is_over(self, client_ip: str) -> bool:
        """This address has no more requests in this minute."""
        return len(self._recent(client_ip)) >= self.requests_per_minute

    def _count(self, who: str) -> float:
        """One more request of this address, or of this key, and when it was."""
        return _add(self.requests, who, self._WINDOW_SECONDS, self.max_entries)


# ---------------------------------------------------------------------------
# BoundedLoginTracker
# ---------------------------------------------------------------------------


class BoundedLoginTracker:
    """Per-IP failed-login tracker with bounded memory and automatic cleanup.

    Parameters
    ----------
    max_attempts:
        Number of failed attempts within ``lockout_minutes`` before lockout.
    lockout_minutes:
        Duration of the lockout window **and** the sliding window for
        counting failed attempts.
    max_entries:
        Hard cap on the number of tracked IPs, and on the ones that are
        locked out.  Over it, whoever failed longest ago is forgotten.
    """

    _SWEEP_INTERVAL: float = 60.0

    def __init__(
        self,
        max_attempts: int = 5,
        lockout_minutes: int = 15,
        max_entries: int = 10_000,
    ) -> None:
        self.max_attempts = max_attempts
        self.lockout_minutes = lockout_minutes
        self.lockout_seconds: float = lockout_minutes * 60.0
        self.max_entries = max_entries
        self.attempts: dict[str, list[float]] = {}
        self.lockouts: dict[str, float] = {}
        self._cleanup_task: asyncio.Task[None] | None = None

    # -- lifecycle -----------------------------------------------------------

    def start_cleanup(self) -> None:
        """Start the periodic eviction background task."""
        self._cleanup_task = asyncio.create_task(self._periodic_cleanup())
        logger.info(
            "BoundedLoginTracker cleanup task started "
            "(sweep every %.0fs, max_entries=%d)",
            self._SWEEP_INTERVAL,
            self.max_entries,
        )

    async def stop_cleanup(self) -> None:
        """Cancel the periodic eviction task."""
        if self._cleanup_task is not None:
            self._cleanup_task.cancel()
            try:
                await self._cleanup_task
            except asyncio.CancelledError:
                pass
            self._cleanup_task = None
            logger.info("BoundedLoginTracker cleanup task stopped")

    # -- eviction ------------------------------------------------------------

    async def _periodic_cleanup(self) -> None:
        while True:
            await asyncio.sleep(self._SWEEP_INTERVAL)
            self._evict_stale()

    def _evict_stale(self) -> None:
        """Remove expired lockouts (full reset) and stale attempt records.

        Expired lockout means the IP gets a *full reset*: both the lockout
        and the attempt history are deleted so the user starts fresh.
        """
        now = time.monotonic()

        # Phase 1: collect expired lockouts and fully reset them.
        expired_lockout_ips = [
            ip for ip, expiry in self.lockouts.items() if expiry <= now
        ]
        for ip in expired_lockout_ips:
            del self.lockouts[ip]
            self.attempts.pop(ip, None)

        # Phase 2: collect attempt entries with all timestamps beyond window.
        cutoff = now - self.lockout_seconds
        stale_attempt_ips = [
            ip
            for ip, timestamps in self.attempts.items()
            if all(t <= cutoff for t in timestamps)
        ]
        for ip in stale_attempt_ips:
            del self.attempts[ip]

        evicted = len(expired_lockout_ips) + len(stale_attempt_ips)
        if evicted:
            logger.debug(
                "BoundedLoginTracker evicted %d entries "
                "(%d expired lockouts, %d stale attempts)",
                evicted,
                len(expired_lockout_ips),
                len(stale_attempt_ips),
            )

    # -- public API ----------------------------------------------------------

    def is_locked_out(self, ip: str) -> bool:
        """Return ``True`` if *ip* is currently locked out.

        If the lockout has expired, the IP is fully reset (lockout **and**
        attempt history deleted) and ``False`` is returned.
        """
        if ip not in self.lockouts:
            return False
        if time.monotonic() < self.lockouts[ip]:
            return True
        # Expired -- full reset.
        del self.lockouts[ip]
        self.attempts.pop(ip, None)
        return False

    def record_attempt(self, ip: str, success: bool) -> None:
        """Record a login attempt for *ip*.

        On success the IP's history is fully cleared.  On failure the
        attempt is appended, and if the threshold is reached a lockout
        is set.
        """
        if success:
            self.attempts.pop(ip, None)
            self.lockouts.pop(ip, None)
            return

        now = time.monotonic()

        self.attempts[ip] = [*self.attempts.pop(ip, []), now]
        _forget_the_oldest(self.attempts, self.max_entries)

        # Keep only timestamps within the lockout window.
        cutoff = now - self.lockout_seconds
        self.attempts[ip] = [t for t in self.attempts[ip] if t > cutoff]

        if len(self.attempts[ip]) >= self.max_attempts:
            self.lockouts.pop(ip, None)
            self.lockouts[ip] = now + self.lockout_seconds
            _forget_the_oldest(self.lockouts, self.max_entries)
            logger.warning(
                "[SECURITY] IP %s locked out after %d failed login attempts",
                ip,
                self.max_attempts,
            )

    def get_remaining_attempts(self, ip: str) -> int:
        """Return how many failed attempts remain before lockout."""
        now = time.monotonic()
        cutoff = now - self.lockout_seconds
        recent = [t for t in self.attempts.get(ip, []) if t > cutoff]
        return max(0, self.max_attempts - len(recent))
