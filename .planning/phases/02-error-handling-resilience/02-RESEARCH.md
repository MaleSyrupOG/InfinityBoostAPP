# Phase 2: Error Handling & Resilience - Research

**Researched:** 2026-02-03
**Domain:** Python/FastAPI exception handling, discord.py bot resilience, bounded in-memory data structures, structured logging
**Confidence:** HIGH (codebase-driven analysis with verified library documentation)

## Summary

This phase is fundamentally a **code hygiene and resilience hardening** effort across an existing FastAPI backend and discord.py bot. The codebase has extensive silent failure patterns: 48+ `except Exception` handlers in the backend (many with bare `print()` instead of proper logging), 100+ `except Exception` handlers in the bot (most using `print()` with no structured logging at all), 6 bare `except:` handlers in the bot, and multiple silent enum conversion failures that swallow invalid input. The rate limiter uses an unbounded `defaultdict(list)` that grows without limit, and the login tracker has no maximum entry cap. The bot creates a new `aiohttp.ClientSession()` for every single API call (44 occurrences across 7 cog files), which is both wasteful and fragile.

The fix strategy is straightforward: replace `print()` calls with `logging` module usage, make exception handlers specific, add a global FastAPI exception handler for structured error responses, bound the rate limiter and login tracker dictionaries, consolidate bot HTTP sessions into shared per-service instances, and make enum conversions fail explicitly with 422 responses listing valid values.

**Primary recommendation:** Treat this as a systematic audit-and-replace across all files, organized by subsystem (backend logging/errors, backend bounded state, bot exceptions/sessions). No new libraries needed -- Python stdlib `logging`, `collections.OrderedDict`, and `threading.Lock` (or asyncio equivalents) handle everything.

## Standard Stack

No new libraries are needed. This phase uses only what is already installed.

### Core (Already Installed)
| Library | Version | Purpose | Role in Phase |
|---------|---------|---------|---------------|
| fastapi | 0.109.0 | Web framework | Global exception handler, HTTPException patterns |
| python `logging` | stdlib | Structured logging | Replace all `print()` calls |
| python `collections` | stdlib | OrderedDict for LRU | Bounded rate limiter and login tracker |
| aiohttp | 3.9.1 | HTTP client (bot) | Shared ClientSession lifecycle |
| discord.py | 2.3.2 | Discord bot framework | Error handlers, cog error handling |
| httpx | 0.26.0 | HTTP client (backend) | Already used, no change needed |

### Supporting (No Installation Required)
| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| `time` | stdlib | TTL calculations | Rate limiter eviction |
| `asyncio` | stdlib | Locks, background tasks | Thread-safe bounded dict cleanup |
| `uuid` | stdlib | Request ID generation | Structured log context |

### Alternatives Considered
| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| OrderedDict + manual LRU | `cachetools.TTLCache` | External dependency for something achievable in ~30 lines |
| stdlib logging | `structlog` | Better structured logging, but adds a dependency and deviates from CONTEXT decision of human-readable text format |
| Manual rate limiter bounding | `slowapi` | Full rate limiter replacement -- out of scope, too invasive |

## Architecture Patterns

### Recommended Project Structure Changes

No new files are strictly necessary, but these new modules are recommended for maintainability:

```
backend/app/
  errors.py               # NEW: Global exception handler, error response model, error type enum
  logging_config.py        # NEW: Centralized logging setup with PII redaction filter
  middleware.py            # EXTRACT: Move RateLimitMiddleware, LoginAttemptTracker from main.py
                           #          (main.py is 635 lines, middleware deserves its own module)
bot/
  api_client.py           # NEW: Shared base APIClient with per-service sessions
  error_handler.py        # NEW: Global cog error handler, admin alert logic
```

### Pattern 1: FastAPI Global Exception Handler

**What:** A single exception handler that catches all unhandled exceptions and returns the structured error body format.
**When to use:** Every unhandled exception in the backend.

```python
# backend/app/errors.py
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
import logging
import traceback

logger = logging.getLogger(__name__)

class ErrorType:
    """Error type taxonomy for structured error responses."""
    VALIDATION_ERROR = "validation_error"
    AUTHENTICATION_ERROR = "authentication_error"
    AUTHORIZATION_ERROR = "authorization_error"
    NOT_FOUND = "not_found"
    RATE_LIMITED = "rate_limited"
    CONFLICT = "conflict"
    INTERNAL_ERROR = "internal_error"
    BAD_REQUEST = "bad_request"
    SERVICE_UNAVAILABLE = "service_unavailable"

# Map HTTP status codes to error types
STATUS_TO_TYPE = {
    400: ErrorType.BAD_REQUEST,
    401: ErrorType.AUTHENTICATION_ERROR,
    403: ErrorType.AUTHORIZATION_ERROR,
    404: ErrorType.NOT_FOUND,
    409: ErrorType.CONFLICT,
    422: ErrorType.VALIDATION_ERROR,
    429: ErrorType.RATE_LIMITED,
    500: ErrorType.INTERNAL_ERROR,
    503: ErrorType.SERVICE_UNAVAILABLE,
}

def register_exception_handlers(app: FastAPI):
    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException):
        error_type = STATUS_TO_TYPE.get(exc.status_code, ErrorType.INTERNAL_ERROR)
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "type": error_type,
                    "message": exc.detail,
                }
            },
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        fields = []
        for error in exc.errors():
            loc = ".".join(str(l) for l in error["loc"] if l != "body")
            fields.append({"field": loc, "message": error["msg"]})
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "type": ErrorType.VALIDATION_ERROR,
                    "message": "Validation failed",
                    "fields": fields,
                }
            },
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        logger.error(
            "Unhandled exception on %s %s: %s",
            request.method, request.url.path,
            traceback.format_exc(),
        )
        return JSONResponse(
            status_code=500,
            content={
                "error": {
                    "type": ErrorType.INTERNAL_ERROR,
                    "message": "Internal server error",
                }
            },
        )
```

### Pattern 2: Bounded Rate Limiter with TTL Eviction

**What:** Replace the unbounded `defaultdict(list)` with a capped dictionary that evicts expired entries and enforces a maximum size.
**When to use:** Rate limiter middleware and login attempt tracker.

The current rate limiter (`self.requests = defaultdict(list)`) never removes entries for IPs that stop making requests. Under 10,000+ unique IPs, the dict grows unboundedly.

**Recommended approach: TTL-based eviction with periodic sweep + hard cap.**

Rationale for TTL over LRU: The rate limiter already has time-based semantics (requests older than 60 seconds are irrelevant). LRU would keep recently-active but expired entries. TTL directly aligns with the domain. A periodic background sweep (every 60 seconds) cleans expired entries, and a hard cap of 50,000 entries prevents unbounded growth even if the sweep is delayed.

```python
import time
import asyncio

class BoundedRateLimiter:
    def __init__(self, requests_per_minute: int = 60, max_entries: int = 50_000):
        self.requests_per_minute = requests_per_minute
        self.max_entries = max_entries
        self.requests: dict[str, list[float]] = {}
        self._cleanup_task = None

    def start_cleanup(self):
        """Start periodic cleanup task. Call during app lifespan startup."""
        self._cleanup_task = asyncio.create_task(self._periodic_cleanup())

    async def stop_cleanup(self):
        """Stop periodic cleanup. Call during app lifespan shutdown."""
        if self._cleanup_task:
            self._cleanup_task.cancel()
            try:
                await self._cleanup_task
            except asyncio.CancelledError:
                pass

    async def _periodic_cleanup(self):
        while True:
            await asyncio.sleep(60)
            self._evict_expired()

    def _evict_expired(self):
        now = time.monotonic()
        cutoff = now - 60
        expired = [ip for ip, times in self.requests.items() if not times or times[-1] < cutoff]
        for ip in expired:
            del self.requests[ip]

    def check_and_record(self, client_ip: str) -> bool:
        """Returns True if request is allowed, False if rate-limited."""
        now = time.monotonic()
        cutoff = now - 60

        # Hard cap: if at max entries and this is a new IP, evict expired first
        if client_ip not in self.requests and len(self.requests) >= self.max_entries:
            self._evict_expired()
            # If still at cap after eviction, reject (safety valve)
            if len(self.requests) >= self.max_entries:
                return False

        times = self.requests.get(client_ip, [])
        times = [t for t in times if t > cutoff]

        if len(times) >= self.requests_per_minute:
            self.requests[client_ip] = times
            return False

        times.append(now)
        self.requests[client_ip] = times
        return True
```

### Pattern 3: Bounded Login Attempt Tracker

**What:** Add max entries cap + sweep to the LoginAttemptTracker.
**When to use:** The global `login_tracker` in main.py.

Current issues:
- `self.attempts = defaultdict(list)` -- unbounded
- `self.lockouts = {}` -- unbounded
- Successful login clears attempts but does not remove the dict key (empty list persists)
- No periodic cleanup of expired lockouts

**Recommended approach:** Max entries (10,000 -- login attempts are IP-based, same as rate limiter but much lower volume) + full reset after lockout expiry (as decided in CONTEXT). Periodic sweep of expired lockouts and stale attempt entries.

```python
class BoundedLoginTracker:
    def __init__(self, max_attempts: int = 5, lockout_minutes: int = 15, max_entries: int = 10_000):
        self.max_attempts = max_attempts
        self.lockout_minutes = lockout_minutes
        self.max_entries = max_entries
        self.attempts: dict[str, list[float]] = {}
        self.lockouts: dict[str, float] = {}

    def is_locked_out(self, ip: str) -> bool:
        if ip in self.lockouts:
            if time.monotonic() < self.lockouts[ip]:
                return True
            # Lockout expired: full reset (per CONTEXT decision)
            del self.lockouts[ip]
            self.attempts.pop(ip, None)
        return False

    def _evict_stale(self):
        now = time.monotonic()
        cutoff = now - (self.lockout_minutes * 60)
        # Remove expired lockouts
        expired_lockouts = [ip for ip, expiry in self.lockouts.items() if expiry <= now]
        for ip in expired_lockouts:
            del self.lockouts[ip]
            self.attempts.pop(ip, None)
        # Remove stale attempt entries
        stale = [ip for ip, times in self.attempts.items() if not times or times[-1] < cutoff]
        for ip in stale:
            del self.attempts[ip]
```

### Pattern 4: Shared aiohttp ClientSession in Bot

**What:** Replace per-request `aiohttp.ClientSession()` creation with shared per-service sessions.
**When to use:** All bot API calls to the backend.

Current state: Every single API method in every bot cog does `async with aiohttp.ClientSession() as session:` -- creating and destroying a session (and its TCP connection pool) for each call. There are 44 instances of this pattern across 7 files. Also, `bot/main.py` line 344 creates `aiohttp.ClientSession()` inside the SLA monitoring loop.

The aiohttp documentation explicitly warns against this: creating a session per request defeats connection pooling and adds overhead.

**Recommended approach:** One shared session per service target, created during bot startup (in `setup_hook`) and closed during bot shutdown.

```python
# bot/api_client.py
import aiohttp
from config import Config

class BackendAPIClient:
    """Shared HTTP client for backend API communication.

    Single session reused across all cog API calls to the backend service.
    """

    def __init__(self):
        self.base_url = Config.API_URL
        self._session: aiohttp.ClientSession | None = None

    async def start(self):
        self._session = aiohttp.ClientSession(
            base_url=self.base_url,
            headers={"X-Bot-Key": Config.BOT_API_KEY},
            timeout=aiohttp.ClientTimeout(total=15),
        )

    async def close(self):
        if self._session and not self._session.closed:
            await self._session.close()

    @property
    def session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            raise RuntimeError("API client session not started")
        return self._session

    # All API methods use self.session instead of creating new sessions
    async def get_order(self, order_number: str) -> dict | None:
        try:
            async with self.session.get(f"/bot/orders/{order_number}") as resp:
                if resp.status == 200:
                    return await resp.json()
                return None
        except aiohttp.ClientError as e:
            logger.error("Backend API error fetching order %s: %s", order_number, e)
            return None
```

All 6 cog-level `APIClient` classes (orders, admin, tickets, utilities, applications, advertiser) currently duplicate the same pattern. They should all be replaced with a single shared `BackendAPIClient` instance attached to the bot object.

### Pattern 5: Enum Validation with Explicit 422 Response

**What:** Replace silent enum conversion failures with explicit HTTP 422 responses listing valid values.
**When to use:** Every place where string-to-enum conversion happens in API endpoints.

Current silent failures found:

1. **`routers/audit.py:127-129`**: `AuditAction(action)` wrapped in `try/except ValueError: pass` -- invalid action silently becomes `None`, returns unfiltered results
2. **`routers/audit.py:399-401`**: `WebhookDeliveryStatus(status)` -- same silent pass pattern
3. **`routers/bot.py:156-160`**: `region_map.get()` with fallback -- invalid region silently becomes EU, invalid faction silently becomes Horde
4. **`routers/bot.py:283-291`**: Status filter silently ignored if invalid -- no error returned
5. **`routers/bot.py:384-392`**: Status update silently ignored if invalid -- order status unchanged, no error
6. **`routers/bot.py:646`**: PaymentMethod silently defaults to TRADE
7. **`routers/bot.py:654`**: TransactionType silently defaults to PAYMENT
8. **`routers/bot.py:134-135`**: Invalid UUID silently passed

**Standard fix pattern:**

```python
def validate_enum(value: str, enum_class: type, field_name: str):
    """Validate and convert a string to an enum, or raise HTTPException with valid values."""
    try:
        return enum_class(value)
    except ValueError:
        valid_values = [e.value for e in enum_class]
        raise HTTPException(
            status_code=422,
            detail=f"Invalid {field_name} '{value}'. Valid values: {', '.join(valid_values)}"
        )
```

### Pattern 6: Structured Logging with PII Redaction

**What:** Replace all `print()` calls with `logging` calls using a centralized config with PII redaction.
**When to use:** All backend and bot code.

Current state:
- Backend: 48 `print()` calls across 13 files, only 22 `logger.` calls in 2 files
- Bot: 294 `print()` calls across 8 files, zero `import logging` statements

```python
# backend/app/logging_config.py
import logging
import re

PII_PATTERNS = [
    (re.compile(r'\b[\w.-]+@[\w.-]+\.\w+\b'), '[REDACTED_EMAIL]'),
    (re.compile(r'\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b'), '[REDACTED_IP]'),
    (re.compile(r'Bearer\s+[A-Za-z0-9._-]+'), 'Bearer [REDACTED_TOKEN]'),
    (re.compile(r'(?i)(password|secret|token|api.?key)\s*[=:]\s*\S+'), r'\1=[REDACTED]'),
]

class PIIRedactionFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            for pattern, replacement in PII_PATTERNS:
                record.msg = pattern.sub(replacement, record.msg)
        return True

def setup_logging(debug: bool = False):
    level = logging.DEBUG if debug else logging.INFO
    formatter = logging.Formatter(
        "%(asctime)s %(levelname)-8s [%(name)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    handler = logging.StreamHandler()
    handler.setFormatter(formatter)
    handler.addFilter(PIIRedactionFilter())

    root = logging.getLogger()
    root.setLevel(level)
    root.handlers.clear()
    root.addHandler(handler)
```

### Anti-Patterns to Avoid
- **`except Exception: pass`**: Never swallow exceptions silently. Always log or re-raise.
- **`except Exception as e: print(f"Error: {e}")`**: Use `logger.error()` with the module name, not `print()`.
- **`except:` (bare)**: Catches `SystemExit`, `KeyboardInterrupt`, `GeneratorExit` -- always specify at minimum `Exception`.
- **Creating aiohttp.ClientSession per request**: Defeats connection pooling. Use shared session.
- **Silent enum conversion with fallback**: Always fail explicitly on invalid enum values in API endpoints.

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| PII redaction | Regex per log statement | Centralized logging.Filter | Single point of maintenance, guaranteed coverage |
| Request ID | Manual UUID in each handler | Middleware that sets `request.state.request_id` | Consistent, automatic |
| Rate limiter eviction | Complex LRU reimplementation | Simple TTL sweep + hard cap | Domain is time-based; LRU adds complexity without benefit |
| Session management | Custom connection pool | aiohttp.ClientSession (built-in pool) | Already handles connection reuse, keepalive, DNS caching |
| Error response formatting | Manual JSONResponse per handler | Global exception handler | One place to maintain, consistent format |

**Key insight:** Every problem in this phase has a stdlib or existing-library solution. No external packages needed.

## Common Pitfalls

### Pitfall 1: Breaking the Frontend Error Contract
**What goes wrong:** Changing error response format from `{"detail": "..."}` (FastAPI default) to `{"error": {"type": "...", ...}}` breaks existing frontend error handling.
**Why it happens:** Frontend likely parses `response.data.detail` everywhere.
**How to avoid:**
1. Check frontend error handling code before changing the backend response shape
2. Consider keeping `detail` field alongside new `error` object during transition, OR
3. Update frontend error handling as part of this phase (but CONTEXT says "No API changes beyond error response shape" -- the change IS the new shape)
**Warning signs:** Frontend showing "undefined" or blank error messages after backend deploy.

### Pitfall 2: aiohttp Session Lifecycle in Bot
**What goes wrong:** Session created before bot connects to Discord gateway, or session not closed during shutdown, causing resource leaks and "Unclosed client session" warnings.
**Why it happens:** Bot startup order: `setup_hook` -> `on_ready`. Sessions need to be created in `setup_hook` and closed in a `close()` override or `on_close` event.
**How to avoid:** Create session in `setup_hook`, close in `async def close(self)` override on the Bot class.
**Warning signs:** "Unclosed client session" warnings in logs at shutdown.

### Pitfall 3: Rate Limiter Using `time.time()` vs `time.monotonic()`
**What goes wrong:** `time.time()` can jump backwards (NTP adjustment, DST, etc.), causing rate limiter to either reset or lock out all IPs.
**Why it happens:** Current code uses `time.time()`.
**How to avoid:** Use `time.monotonic()` for all rate limiter and login tracker timestamps. It is monotonically increasing and unaffected by system clock changes.
**Warning signs:** Sporadic rate limit lockouts after NTP sync.

### Pitfall 4: Logging Sensitive Data in Exception Messages
**What goes wrong:** `except Exception as e: logger.error(f"Failed: {e}")` -- the exception message itself may contain PII (e.g., database errors include query data, Discord API errors include user IDs).
**Why it happens:** Exception messages are not sanitized before logging.
**How to avoid:** Apply PII redaction filter to the logging handler, not individual log statements. Also, avoid formatting user data into exception messages.
**Warning signs:** PII appearing in log files despite "redaction" code.

### Pitfall 5: Concurrent Modification of Bounded Dicts
**What goes wrong:** The rate limiter runs in async middleware. If `_evict_expired()` runs during a request check, you get `RuntimeError: dictionary changed size during iteration`.
**Why it happens:** Python dict iteration is not safe during modification.
**How to avoid:** Collect keys to delete first (`expired = [...]`), then delete in a separate loop. The async event loop is single-threaded so no lock is needed -- but do NOT yield (await) between the iteration and deletion.
**Warning signs:** `RuntimeError: dictionary changed size during iteration` in rate limiter logs.

### Pitfall 6: Bot Global Error Handler Swallowing Interaction Errors
**What goes wrong:** A global `on_command_error` or `cog_command_error` handler catches everything but does not respond to the interaction, leaving the user seeing "This interaction failed" after 3 seconds.
**Why it happens:** discord.py requires that every interaction receives a response within 3 seconds.
**How to avoid:** Always `await interaction.response.send_message(...)` or `await interaction.followup.send(...)` in the error handler, using `ephemeral=True`.
**Warning signs:** Users seeing "This interaction failed" in Discord.

## Code Examples

### Backend: Replace print() with logger

**Before (current):**
```python
# routers/orders.py:48
except Exception as e:
    print(f"[Orders] Failed to notify bot: {e}")
```

**After:**
```python
import logging
logger = logging.getLogger(__name__)

# ...
except httpx.HTTPError as e:
    logger.warning("Failed to notify bot of order completion %s: %s", order_number, e)
except Exception as e:
    logger.error("Unexpected error notifying bot of order completion %s: %s", order_number, e, exc_info=True)
```

### Backend: Enum Validation Helper

**Before (current -- routers/audit.py:126-129):**
```python
action_enum = None
if action:
    try:
        action_enum = AuditAction(action)
    except ValueError:
        pass  # silently ignores invalid action
```

**After:**
```python
from app.errors import validate_enum

action_enum = None
if action:
    action_enum = validate_enum(action, AuditAction, "action")
```

### Bot: Shared Session Usage

**Before (current -- every cog):**
```python
class APIClient:
    async def get_order(self, order_number: str) -> dict | None:
        async with aiohttp.ClientSession() as session:  # New session every call!
            try:
                async with session.get(f"{self.base_url}/bot/orders/{order_number}", ...) as resp:
                    ...
```

**After:**
```python
class OrdersCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.api = bot.api_client  # Shared session from bot instance

    async def get_order(self, order_number: str) -> dict | None:
        try:
            async with self.api.session.get(f"/bot/orders/{order_number}") as resp:
                if resp.status == 200:
                    return await resp.json()
                return None
        except aiohttp.ClientError as e:
            logger.error("API error fetching order %s: %s", order_number, e)
            return None
```

### Bot: Cog-Level Error Handler

```python
# In each cog or as a global tree error handler
@bot.tree.error
async def on_app_command_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
    if isinstance(error, app_commands.CheckFailure):
        await interaction.response.send_message("You don't have permission.", ephemeral=True)
    elif isinstance(error, app_commands.CommandOnCooldown):
        await interaction.response.send_message(f"Cooldown: try again in {error.retry_after:.0f}s", ephemeral=True)
    else:
        logger.error("Command error in %s: %s", interaction.command.name if interaction.command else "unknown", error, exc_info=True)
        try:
            if interaction.response.is_done():
                await interaction.followup.send("Something went wrong. Please try again.", ephemeral=True)
            else:
                await interaction.response.send_message("Something went wrong. Please try again.", ephemeral=True)
        except discord.HTTPException:
            pass  # Interaction already expired
```

## Codebase Audit Results

### Backend: Exception Handler Inventory

**Files with `except Exception` (need specific exception types):**

| File | Count | Pattern |
|------|-------|---------|
| `main.py` | 6 | Audit middleware, health check, WebSocket, SLA monitoring |
| `websocket.py` | 4 | Silent `pass` on close (2 are acceptable -- closing already-dead connections) |
| `database.py` | 1 | Session rollback (acceptable -- re-raises) |
| `routers/orders.py` | 4 | Bot notification failures (print, not log) |
| `routers/bot.py` | 2 | Tracking webhook, payment confirm webhook |
| `routers/admin.py` | 3 | Payout webhook, various operations |
| `routers/booster_applications.py` | 2 | Application webhook calls |
| `routers/advertiser_applications.py` | 2 | Application webhook calls |
| `routers/audit.py` | 1 | CSV import |
| `routers/customer_experience.py` | 3 | Screenshot upload, review webhook |
| `routers/operations.py` | 2 | Dispute creation webhook |
| `routers/booster_payments.py` | 1 | Payment webhook |
| `routers/services.py` | 2 | File upload operations |
| `routers/transactions.py` | 1 | Payout webhook |
| `routers/customer.py` | 1 | Notification call |
| `routers/advertiser.py` | 1 | Earnings calculation |
| `services/notification_service.py` | 8 | Push, email, Discord DM notifications |
| `services/email_service.py` | 1 | SMTP send |
| `services/webhook_service.py` | 1 | Webhook delivery |

**Total: ~48 handlers needing audit**

**Backend: Silent enum failures found:**
1. `routers/audit.py:127-129` -- AuditAction pass
2. `routers/audit.py:399-401` -- WebhookDeliveryStatus pass
3. `routers/bot.py:134-135` -- UUID parse pass (acceptable for fallback logic)
4. `routers/bot.py:156-160` -- Region/Faction silent default
5. `routers/bot.py:283-291` -- OrderStatus filter silently ignored
6. `routers/bot.py:384-392` -- OrderStatus update silently ignored
7. `routers/bot.py:646` -- PaymentMethod silent default
8. `routers/bot.py:654` -- TransactionType silent default
9. `routers/bot.py:969-977` -- OrderStatus filter silently ignored (advertiser endpoint)

**Backend: print() vs logger usage:**
- 48 `print()` calls across 13 files
- 22 `logger.` calls in only 2 files (`main.py`, `transactions.py`)

### Bot: Exception Handler Inventory

**Files with `except Exception` (need specific types):**

| File | Count | Bare `except:` |
|------|-------|-----------------|
| `main.py` | 80+ | 0 |
| `cogs/orders.py` | 15 | 1 |
| `cogs/admin.py` | 15 | 1 |
| `cogs/tickets.py` | 25+ | 0 |
| `cogs/utilities.py` | 7 | 2 |
| `cogs/applications.py` | 12 | 2 |
| `cogs/advertiser.py` | 4 | 0 |
| `cogs/services.py` | 2 | 0 |

**Total: ~100+ handlers needing audit, 6 bare `except:` to fix immediately**

**Bot: aiohttp.ClientSession per-request creation:**
- 44 occurrences across 7 files (every API method in every cog)
- Plus 1 in `main.py:344` (SLA monitoring)
- Plus `httpx.AsyncClient()` in `main.py:611` (advertiser application message ID save -- uses httpx instead of aiohttp, inconsistently)

**Bot: Zero logging module usage:**
- 0 `import logging` statements
- 294 `print()` calls across 8 files

### Bounded State: Current Implementation Issues

**Rate Limiter (`main.py:62-93`):**
- `self.requests = defaultdict(list)` -- unbounded
- Only cleans entries during request processing -- IPs that stop making requests are never evicted
- Uses `time.time()` instead of `time.monotonic()`
- No maximum entry cap

**Login Tracker (`main.py:233-274`):**
- `self.attempts = defaultdict(list)` -- unbounded
- `self.lockouts = {}` -- unbounded
- Expired lockouts only cleaned on `is_locked_out()` check for that specific IP
- Successful login clears attempt list but leaves empty entry in dict
- Uses `time.time()` instead of `time.monotonic()`
- No maximum entry cap
- No periodic cleanup

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| `print()` debugging | `logging` module with structured fields | Always was the standard | Enables log aggregation, filtering, and rotation |
| Per-request aiohttp sessions | Shared session with connection pool | aiohttp docs always recommended this | Reduces TCP overhead, enables connection reuse |
| `time.time()` for intervals | `time.monotonic()` for durations | Python 3.3+ | Immune to NTP/clock adjustments |
| `except Exception: pass` | Specific exception types + logging | Always was the standard | Enables debugging, prevents silent data corruption |

**Deprecated/outdated:**
- Nothing deprecated in the current stack. FastAPI 0.109.0, aiohttp 3.9.1, discord.py 2.3.2 are all current enough for this work.

## Discretion Recommendations

### Rate Limiter Eviction Strategy: TTL with Periodic Sweep + Hard Cap
**Recommendation:** TTL-based eviction, not LRU.
**Rationale:** The rate limiter's domain is inherently time-based (requests per minute). An expired entry has zero value regardless of recency. LRU would keep recently-accessed but expired entries. TTL with a 60-second periodic sweep aligns perfectly with the 1-minute window. Hard cap of 50,000 entries (as specified in CONTEXT) acts as safety valve.

### Login Tracker Memory Bounding: Max Entries + Periodic Sweep
**Recommendation:** 10,000 max entries + periodic sweep every 60 seconds.
**Rationale:** Login attempts are much lower volume than general rate limiting. 10,000 entries is generous. Periodic sweep removes expired lockouts and stale attempts. Full reset after lockout expiry (per CONTEXT decision) means entries are cleaned aggressively. Use the same periodic cleanup approach as the rate limiter for consistency.

### Bot Retry Policy Per-Operation
**Recommendation:**

| Operation | Policy | Rationale |
|-----------|--------|-----------|
| DM to user | Log-and-skip | User may have DMs disabled; retrying changes nothing |
| Channel message send | Retry-once (no delay) | Transient Discord API hiccups are common |
| Role assignment | Retry-once with 2s delay | Important for access control, but Discord rate limits are tight |
| Channel creation | Retry-once with 2s delay | Critical for ticket flow |
| Channel deletion | Log-and-skip | Non-critical, can be cleaned manually |
| Backend API call (from bot) | Retry-once with 1s delay | Backend might be temporarily overloaded |
| Ban/kick | Log-and-skip + admin alert | Sensitive operations should not auto-retry |

### Admin Discord Alert Threshold
**Recommendation:** 5 errors in 10 minutes for the same error category, deduped.
**Implementation:** Use a rolling window counter per error category (api_error, discord_error, etc.). When threshold is breached, post a summary to the configured admin channel. Cooldown: do not re-alert the same category for 30 minutes after an alert fires.

### Error Type Taxonomy
**Recommendation:** Keep it simple with HTTP-status-aligned types:

| Type | HTTP Status | When |
|------|-------------|------|
| `validation_error` | 422 | Invalid input, enum validation, schema errors |
| `authentication_error` | 401 | Missing/invalid token |
| `authorization_error` | 403 | Insufficient permissions |
| `not_found` | 404 | Resource does not exist |
| `rate_limited` | 429 | Rate limit exceeded, login lockout |
| `conflict` | 409 | Duplicate resource, state conflict |
| `bad_request` | 400 | Malformed request |
| `internal_error` | 500 | Unhandled server error |
| `service_unavailable` | 503 | Dependency down (DB, bot) |

## Open Questions

1. **Frontend error handling compatibility**
   - What we know: Current frontend expects `{"detail": "..."}` (FastAPI default format)
   - What's unclear: Exact frontend error parsing code; whether it can handle the new `{"error": {...}}` format
   - Recommendation: Before implementing, grep the frontend for `detail` or `.detail` usage in error handling. If widespread, consider a transition period where both `detail` and `error` are present in responses, or update frontend error handling as a sub-task of this phase.

2. **Bot admin/log channel configuration**
   - What we know: There is a hardcoded `SLA_ALERT_CHANNEL_ID = 1319349196163383356` in `bot/main.py:1724`, and `Config.AUDIT_LOG_CHANNEL_ID` exists in `bot/config.py`
   - What's unclear: Whether `AUDIT_LOG_CHANNEL_ID` is the right channel for error alerts, or if a new config entry is needed
   - Recommendation: Add a new `ERROR_ALERT_CHANNEL_ID` config entry (defaulting to `AUDIT_LOG_CHANNEL_ID` if not set) to keep error alerts separate from audit logs.

3. **httpx vs aiohttp inconsistency in bot**
   - What we know: `bot/main.py:611` uses `httpx.AsyncClient()` while everything else uses `aiohttp.ClientSession()`
   - What's unclear: Whether httpx was imported intentionally (bot doesn't have httpx in requirements.txt -- might be installed as a transitive dependency)
   - Recommendation: Standardize on aiohttp in the bot (already a direct dependency). Remove the httpx usage in main.py.

## Sources

### Primary (HIGH confidence)
- **Codebase analysis**: Direct reading of all 60+ Python source files in backend/app/ and bot/
- **FastAPI exception handlers**: FastAPI 0.109.0 documentation on exception handling patterns
- **aiohttp ClientSession**: aiohttp 3.9.1 documentation on session lifecycle and connection pooling
- **discord.py error handling**: discord.py 2.3.2 documentation on app_commands error handlers

### Secondary (MEDIUM confidence)
- **Python logging best practices**: Python stdlib logging module documentation
- **PII redaction patterns**: Standard regex-based filtering approach from logging cookbook

### Tertiary (LOW confidence)
- None -- all findings are based on direct codebase analysis

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH -- no new libraries needed, all stdlib or existing dependencies
- Architecture: HIGH -- patterns derived directly from codebase analysis and official docs
- Pitfalls: HIGH -- identified from actual code patterns in this codebase
- Discretion recommendations: MEDIUM -- based on engineering judgment and codebase context

**Research date:** 2026-02-03
**Valid until:** 2026-03-03 (stable -- no fast-moving dependencies)
