# Story 14.3: External Community API Connection

Status: done

## Story

As an external community operator,
I want to connect to Infinity Boost infrastructure via API,
so that my community can access boosting services through their preferred platform.

## Context: What Already Exists

**Backend:**
- Full REST API at `api.infinityboost.me` — services, orders, boosters, reviews
- JWT-based auth for user endpoints, `X-Bot-Key` header for bot-to-backend comms
- `BoundedRateLimiter` middleware (200 req/min per IP)
- No partner/API key model or scoped permissions for external consumers

**Existing auth patterns:**
- User auth: Discord OAuth → JWT httpOnly cookie
- Bot auth: `X-Bot-Key` header → hardcoded secret
- Admin: role-based `require_permission()` guards

**What's needed:**
- Partner API key model (stored in DB, scoped permissions, per-partner rate limits)
- Partner auth middleware (API key in header → partner context)
- Scoped endpoints: read catalog, create orders, check order status
- Admin CRUD for partner management (create, revoke, configure)
- Order attribution (partner_id on orders for tracking)

## Acceptance Criteria

1. **Given** external community registers for API access **When** approved **Then** receives API credentials with scoped permissions (read catalog, create orders, check status) **And** rate limits configured per partner
2. **Given** partner uses API to create order **When** submitted **Then** partner recorded as order source **And** order follows standard lifecycle
3. **Given** partner queries catalog **When** API responds **Then** only public services returned with current pricing
4. **Given** credentials compromised **When** admin revokes **Then** access immediately stopped **And** in-flight orders continue

## Tasks / Subtasks

- [ ] Task 1: Create Partner API key model + migration (AC: #1, #4)
  - [ ] 1.1 Create `ApiPartner` model: id, name, api_key (hashed), permissions JSONB, rate_limit_per_minute (int), is_active, created_at, revoked_at
  - [ ] 1.2 Permissions scopes: `["catalog:read", "orders:create", "orders:read"]`
  - [ ] 1.3 Create Alembic migration `046_api_partners`

- [ ] Task 2: Partner authentication middleware (AC: #1, #4)
  - [ ] 2.1 Create `get_partner_from_key(api_key)` dependency — looks up partner by hashed key, checks is_active
  - [ ] 2.2 Partner passes key via `X-Partner-Key` header
  - [ ] 2.3 Per-partner rate limiting (uses partner.rate_limit_per_minute instead of global)

- [ ] Task 3: Partner API endpoints (AC: #2, #3)
  - [ ] 3.1 `GET /partner/catalog` — list active services with pricing (scoped by game_id)
  - [ ] 3.2 `GET /partner/catalog/{service_id}` — single service detail
  - [ ] 3.3 `POST /partner/orders` — create order on behalf of customer (requires character details, captures partner_id as order source)
  - [ ] 3.4 `GET /partner/orders/{order_id}` — check order status (partner can only see orders they created)
  - [ ] 3.5 Each endpoint checks partner has required permission scope

- [ ] Task 4: Order attribution (AC: #2)
  - [ ] 4.1 Add `partner_id` column to Order model (nullable FK to api_partners)
  - [ ] 4.2 Set partner_id when order created via partner API
  - [ ] 4.3 Include in migration 046

- [ ] Task 5: Admin partner management (AC: #1, #4)
  - [ ] 5.1 `POST /admin/partners` — create partner, generate API key (return plaintext once only)
  - [ ] 5.2 `GET /admin/partners` — list all partners with stats (orders created, last used)
  - [ ] 5.3 `PUT /admin/partners/{id}` — update permissions, rate limit
  - [ ] 5.4 `DELETE /admin/partners/{id}` — revoke (set is_active=false, set revoked_at)

## Dev Notes

### API Key Security
- Generate key: `secrets.token_urlsafe(32)` — 43-char random string
- Store: SHA-256 hash in DB (never store plaintext)
- Return plaintext ONCE on creation — admin must save it
- Lookup: hash the incoming key, compare to stored hash

### Partner Model
```python
class ApiPartner(Base):
    __tablename__ = "api_partners"
    id: UUID (PK)
    name: str (100)
    api_key_hash: str (64) — SHA-256 hex digest
    permissions: list (JSONB) — ["catalog:read", "orders:create", "orders:read"]
    rate_limit_per_minute: int (default 60)
    is_active: bool (default True)
    created_at: datetime
    revoked_at: datetime | None
    last_used_at: datetime | None
```

### Partner Auth Dependency
```python
async def get_partner(request: Request, db: AsyncSession) -> ApiPartner:
    key = request.headers.get("X-Partner-Key")
    if not key:
        raise HTTPException(401, "Missing X-Partner-Key header")
    key_hash = hashlib.sha256(key.encode()).hexdigest()
    partner = await db.execute(
        select(ApiPartner).where(ApiPartner.api_key_hash == key_hash, ApiPartner.is_active == True)
    )
    ...
```

### Permission Checking
```python
def require_partner_scope(scope: str):
    def checker(partner: ApiPartner = Depends(get_partner)):
        if scope not in (partner.permissions or []):
            raise HTTPException(403, f"Missing permission: {scope}")
        return partner
    return checker
```

### Key Files
- `backend/app/models/partner.py` — NEW: ApiPartner model
- `backend/app/routers/partner.py` — NEW: partner-facing endpoints
- `backend/app/routers/admin.py` — admin partner CRUD
- `backend/app/models/order.py` — add partner_id FK
- `backend/alembic/versions/046_api_partners.py` — NEW migration

### Existing Patterns
- `X-Bot-Key` header auth — similar pattern for partner keys
- `require_permission()` for admin endpoints
- Order creation logic in `orders.py` — reuse for partner order creation
- Alembic revision IDs <= 32 chars

## Dev Agent Record

### Agent Model Used

### Debug Log References

### Completion Notes List

### File List
