# Phase 4: Backend Dependencies (Breaking) - Research

**Researched:** 2026-02-04
**Domain:** FastAPI/Pydantic/uvicorn stack upgrade, JWT library migration, supporting library upgrades
**Confidence:** HIGH (codebase inventory verified, official docs/changelogs consulted)

## Summary

This phase upgrades 9 backend dependencies with breaking API changes across the FastAPI/Pydantic ecosystem, replaces python-jose with PyJWT for JWT operations, and upgrades supporting libraries (aiofiles, pywebpush, python-multipart). The codebase was thoroughly inventoried to map every impact point.

The codebase is already on Pydantic v2 (2.5.3) and uses v2-style `field_validator` and `model_validate()`. However, it uses the **deprecated `class Config:` pattern** everywhere instead of `model_config = ConfigDict(...)`. There are **zero `.dict()` calls** (already migrated to `model_dump()`), but **30 instances of `class Config:`** that must be converted. The JWT usage is isolated to a single file (`services/auth.py`) with simple HS256 encode/decode. The httpx usage has **no deprecated patterns** (no `app=`, no `proxies=`), so the httpx upgrade is low-risk.

**Primary recommendation:** Execute as three plans in sequence: (1) FastAPI+Pydantic+pydantic-settings+uvicorn (tightly coupled), (2) python-jose to PyJWT + httpx, (3) aiofiles+pywebpush+python-multipart. This matches the existing plan structure.

## Standard Stack

### Target Versions

| Library | Current | Target | Purpose | Breaking? |
|---------|---------|--------|---------|-----------|
| FastAPI | 0.109.0 | 0.128.0 | Web framework | YES |
| Pydantic | 2.5.3 | 2.12.5 | Data validation | YES (deprecations) |
| pydantic-settings | 2.1.0 | 2.12.0 | Settings management | YES (env_prefix) |
| uvicorn | 0.27.0 | 0.40.0 | ASGI server | YES (workers deprecation) |
| httpx | 0.26.0 | 0.28.1 | HTTP client | YES (app= removed) |
| python-jose | 3.3.0 | REMOVE | JWT (abandoned) | N/A |
| PyJWT | NEW | 2.11.0 | JWT replacement | N/A |
| aiofiles | 23.2.1 | 25.1.0 | Async file I/O | Minor |
| pywebpush | 1.14.0 | 2.2.0 | Web push notifications | YES (NoData exception) |
| python-multipart | 0.0.6 | 0.0.22 | Multipart form parsing | YES (import rename) |

### Installation

```bash
pip install fastapi==0.128.0 pydantic==2.12.5 pydantic-settings==2.12.0 uvicorn[standard]==0.40.0 httpx==0.28.1 PyJWT[cryptography]==2.11.0 aiofiles==25.1.0 pywebpush==2.2.0 python-multipart==0.0.22
```

Note: `python-jose[cryptography]` must be removed from requirements.txt.

## Codebase Inventory

### JWT Usage (python-jose) -- 1 file, 3 call sites

| File | Line | Usage | Migration |
|------|------|-------|-----------|
| `app/services/auth.py` | 2 | `from jose import JWTError, jwt` | `import jwt; from jwt.exceptions import InvalidTokenError` |
| `app/services/auth.py` | 25 | `jwt.encode(to_encode, key, algorithm=alg)` | `jwt.encode(to_encode, key, algorithm=alg)` -- identical API |
| `app/services/auth.py` | 30 | `jwt.decode(token, key, algorithms=[alg])` | `jwt.decode(token, key, algorithms=[alg])` -- identical API |
| `app/services/auth.py` | 33 | `except JWTError:` | `except (jwt.InvalidTokenError, jwt.DecodeError, jwt.ExpiredSignatureError):` or just `except jwt.PyJWTError:` |

**Current JWT configuration** (from `config.py`):
- Algorithm: `HS256` (HMAC-SHA256 symmetric)
- Secret: `secret_key` (generated via `openssl rand -hex 32`)
- Expiry: 24 hours (`access_token_expire_minutes = 1440`)
- Claims: `{"sub": discord_id, "exp": expiry}` -- minimal, no role in token

**Discretion recommendation (algorithm):** Keep HS256. It is appropriate for this architecture (single backend is both issuer and verifier). Changing to RS256 adds unnecessary complexity with zero benefit since there are no external token consumers.

**Discretion recommendation (claims):** Keep current minimal claims. The token only carries `sub` (discord_id). Role is fetched from DB on every request via `get_current_user()`, which is correct -- role changes take effect immediately.

### Pydantic Schemas -- Complete Inventory

**Total Pydantic BaseModel subclasses: ~75 across 6 schema files + 12 router files**

#### Schema files (app/schemas/)

| File | Models | `class Config` | `field_validator` | Notes |
|------|--------|----------------|-------------------|-------|
| `user.py` | 4 (UserBase, UserCreate, UserUpdate, UserResponse, TokenResponse) | 1 (UserResponse) | 0 | Clean, uses `str \| None` |
| `order.py` | 11 (OrderBase, OrderCreate, OrderUpdate, OrderRollResponse, OrderResponse, OrderDetailResponse, OrderListResponse, OrderRollCreate, OrderRollResult, StartRollRequest, RollWinnerResponse) | 3 (OrderRollResponse, OrderResponse, OrderDetailResponse) | 4 (validate_names, validate_class, validate_notes, validate_referral_code) | OrderRollCreate has `pass` (literal empty body -- valid but flagged by CLAUDE.md) |
| `service.py` | 5 (ServiceOptionCreate, ServiceOptionResponse, ServiceBase, ServiceCreate, ServiceUpdate, ServiceResponse) | 2 (ServiceOptionResponse, ServiceResponse) | 0 | Clean |
| `transaction.py` | 4 (TransactionBase, TransactionCreate, TransactionResponse, TransactionWithOrderResponse, TransactionListResponse) | 2 (TransactionResponse, TransactionWithOrderResponse) | 0 | Clean |
| `advertiser_application.py` | 5 (Create, Review, Response, MessageUpdate, StatusCheck) | 1 (Response) | 12 | Heavy validation |
| `booster_application.py` | 5 (Create, Review, Response, MessageUpdate, StatusCheck) | 1 (Response) | 12 | Heavy validation |

#### Inline schemas in routers

| File | Models | `class Config` | `field_validator` |
|------|--------|----------------|-------------------|
| `routers/customer.py` | 7 (ReviewCreate, ReviewResponse, SavedCharacterCreate, SavedCharacterResponse, ReferralResponse, OrderProgressCreate, OrderProgressResponse, BoosterProfileResponse) | 4 | 6 |
| `routers/customer_experience.py` | 6 (OrderFavoriteCreate, OrderFavoriteResponse, ReorderFromFavoriteRequest, LiveTrackingUpdate, LiveTrackingResponse, OrderScreenshotResponse, ETAResponse) | 3 | 1 |
| `routers/push.py` | 3 (PushSubscriptionCreate, PushSubscriptionUpdate, PushSubscriptionResponse) | 1 | 0 |
| `routers/notifications.py` | 2 (NotificationResponse, NotificationListResponse) | 1 | 0 |
| `routers/bot.py` | 3 (BotOrderCreate, BotOrderResponse, BotOrderUpdate) | 0 | 0 |
| `routers/audit.py` | 6 (AuditLogResponse, WebhookCreate, WebhookUpdate, WebhookResponse, WebhookDeliveryResponse, BulkImportResult) | 3 | 0 |
| `routers/advertiser.py` | 5 (AdvertiserOrderResponse, AdvertiserOrderListResponse, AdvertiserEarningsResponse, CreateOrderRequest, CreateOrderResponse) | 1 | 0 |
| `routers/advertiser_payments.py` | 7 (InitiatePaymentRequest, InitiatePaymentResponse, PaymentResponse, AdvertiserPaymentResponse, ConfirmPaymentRequest, PaymentListResponse, AdvertiserPaymentListResponse) | 3 | 0 |
| `routers/booster_payments.py` | 7 (same structure as advertiser_payments) | 3 | 0 |
| `routers/marketing.py` | ~12 (BundleItemCreate, BundleCreate, BundleUpdate, BundleItemResponse, BundleResponse, FlashSaleCreate, etc.) | 0 | 0 |
| `routers/operations.py` | ~6 (ShiftCreate, ShiftUpdate, AutoAssignConfigUpdate, etc.) | 0 | 0 |

#### Totals

| Pattern | Count | Action Required |
|---------|-------|-----------------|
| `class Config: from_attributes = True` | 30 | Convert to `model_config = ConfigDict(from_attributes=True)` |
| `class Config: env_file / extra` (Settings) | 1 | Convert to `model_config = SettingsConfigDict(env_file=".env", extra="ignore")` |
| `@field_validator` with `@classmethod` | ~35 | Already v2-compatible -- no change needed |
| `model_validate()` calls | ~40 | Already v2-compatible -- no change needed |
| `model_dump()` calls | ~7 | Already v2-compatible -- no change needed |
| `.dict()` calls | 0 | None found -- already migrated |
| `.json()` calls (Pydantic) | 0 | Only `response.json()` (httpx) -- not affected |
| `from_orm()` calls | 0 | Already uses `model_validate()` |
| `Optional[X]` (typing module) | ~80+ | In services, models, routers -- NOT in Pydantic schemas (schemas use `X \| None`) |

### ORM Mode Usage

All 30 `class Config` blocks contain `from_attributes = True`. This is the Pydantic v2 name for ORM mode. It is correct and does NOT need to change -- only the `class Config` wrapper itself needs to become `model_config = ConfigDict(from_attributes=True)`.

### Custom Validators Inventory

All validators use the Pydantic v2 `@field_validator` + `@classmethod` pattern. **Zero instances of Pydantic v1 `@validator`**. No migration needed for validator signatures.

Validators by schema file:
- `schemas/order.py`: 4 validators (character names, class, notes, referral code)
- `schemas/advertiser_application.py`: 12 validators (discord_id, username, character_name, realm, region, experience, availability, languages, why_join, previous_communities, admin_notes)
- `schemas/booster_application.py`: 12 validators (discord_id, username, character_name, realm, region, experience, specialties, hours, raiderio_url, warcraftlogs_url, admin_notes)
- `routers/customer.py`: 6 validators (rating, comment, names, region, faction, class)
- `routers/customer_experience.py`: 1 validator (step)

### httpx Usage -- 28 call sites across 15 files

All httpx usage follows the pattern:
```python
async with httpx.AsyncClient() as client:
    response = await client.post/get(url, json=..., headers=..., timeout=...)
```

**No deprecated patterns found:**
- No `app=` argument (removed in 0.28)
- No `proxies=` argument (removed in 0.28)
- No `verify=<string>` (deprecated in 0.28)
- No `cert=` argument (deprecated in 0.28)

**Verdict:** httpx upgrade from 0.26.0 to 0.28.1 requires zero code changes.

### aiofiles Usage -- 2 files

| File | Usage |
|------|-------|
| `routers/customer_experience.py` | `async with aiofiles.open(file_path, 'wb') as f:` |
| `routers/operations.py` | `async with aiofiles.open(file_path, 'wb') as f:` |

Standard `async with aiofiles.open()` pattern only. No deprecated APIs used.

**Verdict:** aiofiles upgrade from 23.2.1 to 25.1.0 requires zero code changes.

### pywebpush Usage -- 1 file

| File | Usage |
|------|-------|
| `services/push_service.py` | `from pywebpush import webpush, WebPushException` |
| `services/push_service.py` | `webpush(subscription_info=..., data=json.dumps(payload), vapid_private_key=..., vapid_claims=...)` |

The main breaking change in pywebpush 2.x is that `Webpusher.encode()` raises `NoData` instead of returning `None` when no data is provided. Our code always passes `data=json.dumps(payload)`, so this breaking change does not affect us.

**Verdict:** pywebpush upgrade from 1.14.0 to 2.2.0 likely requires zero code changes, but should be tested.

### python-multipart Usage -- indirect via FastAPI

python-multipart is used indirectly through FastAPI's `UploadFile` and `File` parameters. The codebase does NOT import `multipart` directly. The import rename from `multipart` to `python_multipart` in v0.0.13 does not affect us since FastAPI handles the import internally.

**Files using UploadFile:** 4 routers (customer_experience, services, operations, audit)

**Verdict:** python-multipart upgrade from 0.0.6 to 0.0.22 requires zero direct code changes. FastAPI 0.128.0 already requires `>=0.0.18`.

### response_model Usage -- 83 endpoints

Counted 83 `response_model=` declarations across all routers. These continue to work identically. However, with Pydantic 2.12, the serialization behavior becomes slightly stricter:
- Fields with `None` default that are not set will still be included (current behavior)
- The `exclude_unset` behavior in `model_dump()` is unchanged

**Discretion recommendation (serialization):** Keep current behavior. Do NOT add `response_model_exclude_unset=True` globally. The frontend expects all fields in responses.

## Architecture Patterns

### Migration Pattern: class Config to model_config

**Before (current, deprecated):**
```python
from pydantic import BaseModel

class UserResponse(BaseModel):
    id: UUID
    name: str

    class Config:
        from_attributes = True
```

**After (target):**
```python
from pydantic import BaseModel, ConfigDict

class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
```

### Migration Pattern: Settings class Config to SettingsConfigDict

**Before (current, deprecated):**
```python
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    secret_key: str
    # ...

    class Config:
        env_file = ".env"
        extra = "ignore"
```

**After (target):**
```python
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    secret_key: str
    # ...
```

### Migration Pattern: python-jose to PyJWT

**Before (current):**
```python
from jose import JWTError, jwt

def create_access_token(data: dict) -> str:
    return jwt.encode(data, secret_key, algorithm="HS256")

def decode_token(token: str) -> dict:
    try:
        return jwt.decode(token, secret_key, algorithms=["HS256"])
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid token")
```

**After (target):**
```python
import jwt
from jwt.exceptions import InvalidTokenError

def create_access_token(data: dict) -> str:
    return jwt.encode(data, secret_key, algorithm="HS256")

def decode_token(token: str) -> dict:
    try:
        return jwt.decode(token, secret_key, algorithms=["HS256"])
    except InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token")
```

Key differences:
- `from jose import jwt` becomes `import jwt` (top-level package)
- `JWTError` becomes `jwt.exceptions.InvalidTokenError` (or import directly)
- `jwt.encode()` returns `str` in PyJWT (python-jose also returns `str` for HS256, so no change)
- `jwt.decode()` returns `dict` in both libraries -- identical

### FastAPI 0.122+ Security Status Code Change

**Critical breaking change:** FastAPI 0.122 changed `HTTPBearer` (and other security classes) to return **401** instead of **403** when credentials are missing.

Our code uses `HTTPBearer(auto_error=False)` in `services/auth.py`:
```python
security = HTTPBearer(auto_error=False)
```

Since `auto_error=False`, FastAPI does NOT raise the automatic error -- our `get_current_user()` dependency handles the None case manually with a 401. **No code change needed**, but frontend error handling should be verified to ensure it doesn't depend on 403 from other endpoints.

### Strict Mode Implementation

The user decided to use Pydantic v2 strict mode. This affects how data is coerced:
- `strict=True`: No type coercion (e.g., string `"123"` will NOT be accepted for `int` field)
- `strict=False` (default): Permissive coercion (string `"123"` becomes int `123`)

**Implementation approach:** Add `strict=True` to `ConfigDict` on request schemas (Create/Update models), NOT on response schemas. Response schemas serialize from ORM objects which always have correct types.

```python
class OrderCreate(BaseModel):
    model_config = ConfigDict(strict=True)
    # ...
```

**Risk analysis for strict mode:**
- `BotOrderCreate.service_id: str | None` -- bot sends string, OK
- `BotOrderCreate.total_gold: int` -- bot sends int, OK
- UUID fields sent as strings from frontend -- Pydantic v2 strict mode accepts string UUIDs (UUID type has its own coercion that works even in strict mode)
- `int` fields sent as strings from frontend forms -- THIS IS THE RISK. If the frontend sends `"5"` instead of `5` for integer fields, strict mode will reject it.

**Discretion recommendation:** Apply strict mode incrementally. Start with request schemas, run verification against live frontend requests, fix any frontend type mismatches discovered.

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| JWT encode/decode | Custom JWT logic | PyJWT 2.11.0 | Handles edge cases (exp validation, algorithm verification, timing attacks) |
| Config class migration | Regex find-replace | Manual conversion with ConfigDict | Only 31 instances, mechanical but needs correct imports |
| Pydantic v1/v2 compat layer | Compatibility shim | Direct clean break | Codebase already uses v2 patterns, no compat layer needed |

## Common Pitfalls

### Pitfall 1: pydantic-settings env_prefix regression (v2.2)
**What goes wrong:** pydantic-settings 2.2 had a known regression where `env_prefix` caused `ValidationError` for unrelated environment variables.
**Why it happens:** Changed behavior where ALL env vars were validated against the model, not just prefixed ones.
**How to avoid:** Our `Settings` class does NOT use `env_prefix`, so this does not affect us. However, we do use `extra = "ignore"`, which must remain in the new `SettingsConfigDict` to prevent validation errors from unrecognized env vars.
**Warning signs:** `ValidationError: Extra inputs are not permitted` on startup.

### Pitfall 2: FastAPI 401 vs 403 status code change
**What goes wrong:** Frontend code that catches 403 for auth failures will miss the new 401 responses.
**Why it happens:** FastAPI 0.122 corrected security classes to return 401 per RFC 7235.
**How to avoid:** Our code uses `HTTPBearer(auto_error=False)` and manually returns 401, so this is already handled. But verify no other security utilities or tests depend on 403.
**Warning signs:** Frontend shows "forbidden" instead of redirecting to login.

### Pitfall 3: Forgetting ConfigDict import
**What goes wrong:** `NameError: name 'ConfigDict' is not defined`
**Why it happens:** Mechanical conversion misses the import statement.
**How to avoid:** Every file with `class Config:` needs `from pydantic import ConfigDict` added to its imports (or `from pydantic_settings import SettingsConfigDict` for settings).
**Warning signs:** ImportError on startup.

### Pitfall 4: pywebpush major version bump (1.x to 2.x)
**What goes wrong:** `NoData` exception if `webpush()` is called without data.
**Why it happens:** pywebpush 2.0 changed `Webpusher.encode()` to raise instead of return None.
**How to avoid:** Our code always passes `data=json.dumps(payload)`, so this should not occur. Still, add a guard or test.
**Warning signs:** Unhandled `NoData` exception in push notification sends.

### Pitfall 5: Strict mode breaking frontend requests
**What goes wrong:** 422 Validation Error responses for previously-working requests.
**Why it happens:** Frontend sends `"5"` (string) where schema expects `int`.
**How to avoid:** Test each endpoint with real frontend data before enabling strict mode. Fix frontend to send correct types.
**Warning signs:** Sudden spike in 422 errors after deployment.

### Pitfall 6: python-multipart CVE-2024-24762
**What goes wrong:** Security vulnerability in versions before 0.0.7.
**Why it happens:** Regex-based header option parsing was vulnerable to ReDoS.
**How to avoid:** Upgrading to 0.0.22 resolves this. Our current 0.0.6 is vulnerable.
**Warning signs:** N/A -- this is a security fix, not a behavior change.

## Code Examples

### Complete auth.py migration (python-jose to PyJWT)

```python
# Source: PyJWT docs + python-jose migration guide
# BEFORE:
from jose import JWTError, jwt

# AFTER:
import jwt
from jwt.exceptions import InvalidTokenError

def create_access_token(data: dict, expires_delta: timedelta | None = None) -> str:
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + (expires_delta or timedelta(minutes=settings.access_token_expire_minutes))
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, settings.secret_key, algorithm=settings.algorithm)

def decode_token(token: str) -> dict:
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=[settings.algorithm])
        return payload
    except InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token"
        )
```

### Complete config.py migration (pydantic-settings)

```python
# Source: pydantic-settings docs
from pydantic_settings import BaseSettings, SettingsConfigDict
from functools import lru_cache

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Infinity Boost"
    debug: bool = False
    # ... rest of fields unchanged ...
```

### ConfigDict conversion template (for schemas with from_attributes)

```python
# Source: Pydantic v2 docs
from pydantic import BaseModel, ConfigDict

class OrderResponse(OrderBase):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    order_number: str
    # ... fields unchanged ...
```

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| `class Config:` inner class | `model_config = ConfigDict(...)` | Pydantic 2.0 (deprecated in 2.0, removal in 3.0) | 31 conversions needed |
| python-jose | PyJWT or joserfc | 2024 (python-jose abandoned 2021-2024) | 1 file, 3 call sites |
| `from jose import jwt` | `import jwt` | PyJWT is the standard | Simple import change |
| uvicorn gunicorn workers | uvicorn multiprocess manager | uvicorn 0.30 (2024) | Dockerfile uses plain uvicorn, not affected |
| `httpx.AsyncClient(app=...)` | `httpx.ASGITransport` | httpx 0.28 (2024) | Not used in codebase |

## Deployment & Rollback Strategy

### Discretion recommendation (deployment cadence): Bundle all three plans into a single deployment

**Rationale:**
1. FastAPI 0.128.0 requires `python-multipart>=0.0.18` -- these cannot be deployed separately
2. All changes are backend-only with no database migrations
3. Brief downtime is acceptable (user decision)
4. Pre-tagged Docker image provides instant rollback

**Deployment sequence:**
1. Tag current Docker image: `docker tag backend:latest backend:pre-phase4`
2. Apply all dependency upgrades + code changes
3. Build new Docker image
4. Run verification script
5. If verification fails, rollback: `docker tag backend:pre-phase4 backend:latest`

### Verification Script Pattern

Following Phase 3's pattern (`scripts/verify_deploy.py`), the Phase 4 verification script should:
1. Check backend health endpoint responds
2. Test Discord OAuth flow (or mock JWT creation/validation)
3. Verify a sample of endpoints return valid Pydantic-serialized responses
4. Test push notification sending (if VAPID keys configured)
5. Report installed versions of all upgraded packages

## Open Questions

1. **Strict mode scope**: The user wants strict mode but the full impact on frontend requests is unknown. The verification script should test each endpoint category with representative frontend payloads before strict mode is enabled broadly. Consider enabling strict mode only on Create/Update schemas initially.

2. **pywebpush 2.x API stability**: The changelog for pywebpush 2.x is sparse. The `webpush()` function signature appears unchanged, but integration testing is essential.

3. **FastAPI 0.128 Starlette dependency**: FastAPI 0.128 bumps Starlette to `>=0.40.0,<0.46.0`. Our middleware inherits from `starlette.middleware.base.BaseHTTPMiddleware` which is still supported but has been noted as having performance implications. This is not a blocker for Phase 4 but worth monitoring.

## Sources

### Primary (HIGH confidence)
- Codebase inventory: Direct file reads of all 65 Python files in backend/app/
- [FastAPI Release Notes](https://fastapi.tiangolo.com/release-notes/) -- 0.109 to 0.128 breaking changes
- [Pydantic Migration Guide](https://docs.pydantic.dev/latest/migration/) -- class Config deprecation
- [Pydantic Changelog](https://docs.pydantic.dev/latest/changelog/) -- v2.5 to v2.12 changes
- [PyJWT Documentation](https://pyjwt.readthedocs.io/) -- v2.11.0 API
- [httpx CHANGELOG.md](https://github.com/encode/httpx/blob/master/CHANGELOG.md) -- 0.26 to 0.28 changes
- [uvicorn Release Notes](https://uvicorn.dev/release-notes/) -- 0.27 to 0.40 changes

### Secondary (MEDIUM confidence)
- [PyJWT Migration Issue #942](https://github.com/jpadilla/pyjwt/issues/942) -- python-jose to PyJWT migration guide
- [pydantic-settings Releases](https://github.com/pydantic/pydantic-settings/releases) -- 2.1 to 2.12 changelog
- [python-multipart CHANGELOG.md](https://github.com/Kludex/python-multipart/blob/master/CHANGELOG.md) -- 0.0.6 to 0.0.22 changes
- [pywebpush CHANGELOG.md](https://github.com/web-push-libs/pywebpush/blob/main/CHANGELOG.md) -- 1.14 to 2.2 changes
- [aiofiles Releases](https://github.com/Tinche/aiofiles/releases) -- 23.2 to 25.1 changes

### Tertiary (LOW confidence)
- [FastAPI Discussion #9587](https://github.com/fastapi/fastapi/discussions/9587) -- python-jose abandonment discussion
- [joserfc Migration Guide](https://jose.authlib.org/en/migrations/python-jose/) -- alternative to PyJWT (not selected)

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH -- all versions verified on PyPI, changelogs read
- Architecture patterns: HIGH -- every code pattern inventoried from actual source
- JWT migration: HIGH -- API surface is nearly identical between python-jose and PyJWT for HS256
- Pydantic migration: HIGH -- codebase already on v2, only deprecation cleanup needed
- httpx migration: HIGH -- no deprecated patterns found in codebase
- Strict mode impact: MEDIUM -- theoretical analysis only, needs runtime testing
- pywebpush migration: MEDIUM -- changelog is sparse, API appears stable

**Research date:** 2026-02-04
**Valid until:** 2026-03-04 (stable ecosystem, 30-day window appropriate)
