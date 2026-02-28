# Story 1.7: Admin Create Flash Sales

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As an admin,
I want to create time-limited flash sales on service listings,
so that I can drive urgency and increase order volume during promotional periods.

## Acceptance Criteria

1. **Flash Sale Creation & Application (AC #1):**
   - Given an admin selects a service for a flash sale
   - When they configure the sale with a discount percentage and end date/time
   - Then the sale is applied immediately to the service listing
   - And the original price and sale price are both displayed with the discount highlighted

2. **Customer-Facing Display (AC #2):**
   - Given a flash sale is active
   - When a customer views the service
   - Then a countdown timer or "ends in X hours" indicator is displayed
   - And the discounted gold price is used for order creation

3. **Automatic Expiration (AC #3):**
   - Given a flash sale reaches its end time
   - When the timer expires
   - Then the service automatically reverts to its original price
   - And no manual admin intervention is required for expiration

4. **Overlap Prevention (AC #4):**
   - Given an admin attempts to create overlapping flash sales on the same service
   - When the second sale is submitted
   - Then the system rejects it with an error indicating the existing active sale

## Tasks / Subtasks

- [x] Task 1: Audit existing flash sale infrastructure against AC (AC: #1, #2, #3, #4)
  - [x] 1.1: Verify `FlashSale` model covers all AC fields (starts_at, ends_at, discount, applies_to, service_ids) — PASS
  - [x] 1.2: Verify `create_flash_sale()` service method works — PASS
  - [x] 1.3: Verify `GET /marketing/flash-sales` returns active sales with countdown — PASS
  - [x] 1.4: Verify `GET /marketing/flash-sales/for-service/{id}` checks if service has active sale — PASS
  - [x] 1.5: Verify `POST /marketing/flash-sales` creates sale — PASS (overlap check and audit added)
  - [x] 1.6: Verify FlashSaleBanner.tsx renders on homepage with countdown — PASS
  - [x] 1.7: Identify MISSING: admin management UI (update, delete, list all) — GAP FILLED
  - [x] 1.8: Identify MISSING: overlap prevention for same-service sales — GAP FILLED
  - [x] 1.9: Identify MISSING: service detail/listing flash sale price display — GAP FILLED
  - [x] 1.10: Identify MISSING: audit logging on create/update/delete — GAP FILLED
  - [x] 1.11: Identify MISSING: `PUT` and `DELETE` endpoints for flash sales — GAP FILLED
  - [x] 1.12: Identify MISSING: `GET /marketing/flash-sales/all` admin endpoint — GAP FILLED

- [x] Task 2: Implement overlap prevention (AC: #4)
  - [x] 2.1: Add `_check_flash_sale_overlap()` helper in marketing.py router — query for active/scheduled sales overlapping the same services in the same time window
  - [x] 2.2: Call overlap check in `POST /marketing/flash-sales` — return 409 Conflict with details of the conflicting sale
  - [x] 2.3: Call overlap check in `PUT /marketing/flash-sales/{id}` (exclude self) — return 409 on conflict

- [x] Task 3: Add admin CRUD endpoints for flash sales (AC: #1)
  - [x] 3.1: Add `GET /marketing/flash-sales/all` — admin-only, returns all sales (active + expired + inactive)
  - [x] 3.2: Add `PUT /marketing/flash-sales/{id}` — admin-only, update sale (name, description, discount, dates, is_active, etc.)
  - [x] 3.3: Add `DELETE /marketing/flash-sales/{id}` — admin-only, delete sale
  - [x] 3.4: Add `update_flash_sale()` and `delete_flash_sale()` to MarketingService
  - [x] 3.5: Add `get_all_flash_sales()` to MarketingService (no time filter, for admin)
  - [x] 3.6: Add `commit: bool = True` parameter to `create_flash_sale()` for same-transaction audit logging

- [x] Task 4: Add audit logging for flash sale CRUD (AC: #1)
  - [x] 4.1: Add `FLASH_SALE_UPDATED` and `FLASH_SALE_DELETED` to AuditAction enum
  - [x] 4.2: Create Alembic migration `012_flash_sale_audit_actions.py` for new enum values
  - [x] 4.3: Add AuditLog entries in create/update/delete endpoints (same-transaction pattern from Story 1.6)

- [x] Task 5: Implement customer-facing flash sale display (AC: #1, #2)
  - [x] 5.1: In `ServiceDetail.tsx` — call `GET /marketing/flash-sales/for-service/{id}` to check for active sale
  - [x] 5.2: Display original price crossed out + discounted price + "X% OFF" badge
  - [x] 5.3: Display countdown timer component (reuse `CountdownTimer` from FlashSaleBanner.tsx)
  - [x] 5.4: In service listing (Services.tsx / ServiceCard) — show flash sale badge on cards with active sales

- [x] Task 6: Implement admin flash sale management UI (AC: #1)
  - [x] 6.1: Add "Flash Sales" section in ServicesTab.tsx (below bundles section)
  - [x] 6.2: Flash sale list with cards showing: name, discount, applies_to, time status (active/upcoming/expired), countdown
  - [x] 6.3: Create form in SlidePanel: name, description, discount_type, discount_value, applies_to, category/services selector, start/end datetime pickers, max_uses, homepage settings
  - [x] 6.4: Edit/delete functionality with ConfirmAction
  - [x] 6.5: Add `getAllFlashSales`, `updateFlashSale`, `deleteFlashSale` to frontend marketing API module

- [x] Task 7: Backend tests (AC: #1, #2, #3, #4)
  - [x] 7.1: Test CRUD lifecycle: create → read → update → delete
  - [x] 7.2: Test overlap prevention: two sales on same service in overlapping time window → 409
  - [x] 7.3: Test overlap prevention: non-overlapping time windows → both succeed
  - [x] 7.4: Test overlap prevention: different services → both succeed
  - [x] 7.5: Test `applies_to="all"` overlaps with any service-specific sale
  - [x] 7.6: Test automatic expiration: sale with past end_at excluded from active list
  - [x] 7.7: Test `GET /marketing/flash-sales/for-service/{id}` returns correct sale
  - [x] 7.8: Test auth: non-admin users get 403 on all write endpoints
  - [x] 7.9: Test audit log entries for create/update/delete

- [x] Task 8: Frontend E2E tests (AC: #1, #2)
  - [x] 8.1: Test flash sale section renders in admin ServicesTab
  - [x] 8.2: Test create form opens with all required fields
  - [x] 8.3: Test flash sale cards display discount and time status
  - [x] 8.4: Test service detail page shows flash sale pricing when active
  - [x] 8.5: Test countdown timer renders on service card with active sale

## Dev Notes

### CRITICAL: Existing Implementation (Build On, Do NOT Reinvent)

**This story is a VERIFICATION + GAP-FILL story, not greenfield.** Substantial flash sale infrastructure already exists. Your job is to verify AC compliance and fill specific gaps: (1) overlap prevention, (2) admin CRUD UI + update/delete endpoints, (3) customer-facing sale display on service pages, (4) audit logging.

**Backend FlashSale model ALREADY EXISTS at `backend/app/models/marketing.py` (lines 183-236):**
```python
class FlashSale(Base):
    __tablename__ = "flash_sales"
    # id, name, description, banner_image_url
    # discount_type ("percentage" | "flat"), discount_value
    # applies_to ("all" | "category" | "services")
    # category (str | None), service_ids (JSONB list | None)
    # starts_at (DateTime), ends_at (DateTime)
    # is_active, max_uses, times_used
    # show_on_homepage, homepage_priority
    # created_at, created_by (FK users)

    def is_available(self) -> bool:  # Checks active + time window + max_uses
    def time_remaining_seconds(self) -> int:  # Countdown helper
```

**Backend flash sale service methods ALREADY EXIST at `backend/app/services/marketing_service.py` (lines 254-331):**
```python
class MarketingService:
    async def get_active_flash_sales(db) -> list[FlashSale]  # Time-filtered, ordered by priority
    async def get_homepage_flash_sales(db) -> list[FlashSale]  # Active + show_on_homepage
    async def get_flash_sale_for_service(db, service_id, category) -> FlashSale | None  # Match by all/category/services
    async def create_flash_sale(db, ...) -> FlashSale  # Creates, commits — NO overlap check, NO audit
    async def use_flash_sale(db, sale_id) -> bool  # Increment times_used
```

**Backend flash sale endpoints ALREADY EXIST at `backend/app/routers/marketing.py` (lines 595-683):**
```python
GET  /marketing/flash-sales                          # Public: active sales
GET  /marketing/flash-sales/for-service/{service_id} # Public: check service sale
POST /marketing/flash-sales                          # Admin: create — NO overlap check, NO audit
# MISSING: GET /marketing/flash-sales/all            # Admin: all sales
# MISSING: PUT /marketing/flash-sales/{id}           # Admin: update
# MISSING: DELETE /marketing/flash-sales/{id}        # Admin: delete
```

**Backend flash sale schemas ALREADY EXIST at `backend/app/routers/marketing.py` (lines 99-133):**
```python
class FlashSaleCreate(BaseModel):  # All create fields
class FlashSaleResponse(BaseModel):  # All response fields including time_remaining_seconds, is_available
```

**Frontend FlashSaleBanner component ALREADY EXISTS at `frontend/src/components/FlashSaleBanner.tsx` (112 lines):**
- CountdownTimer component with hours:minutes:seconds
- Fetches from `GET /marketing/flash-sales?homepage_only=true`
- Shows highest-priority sale with discount badge, description, countdown, "Shop Now" CTA
- Refetches every 60 seconds
- Rendered on Home.tsx

**Frontend marketing API module ALREADY EXISTS at `frontend/src/services/api/marketing.ts`:**
```typescript
export interface FlashSale { ... }  // All fields
getFlashSales(homepageOnly: boolean)           // GET /marketing/flash-sales
getFlashSaleForService(serviceId, category?)   // GET /marketing/flash-sales/for-service/{id}
createFlashSale(data)                          // POST /marketing/flash-sales
// MISSING: getAllFlashSales, updateFlashSale, deleteFlashSale
```

**AuditAction enum ALREADY HAS `FLASH_SALE_CREATED` at `backend/app/models/audit.py` line 52:**
```python
FLASH_SALE_CREATED = "flash_sale_created"
# MISSING: FLASH_SALE_UPDATED, FLASH_SALE_DELETED
```

### What's MISSING (Gaps to Fill)

1. **AC #4: Overlap prevention** — `create_flash_sale()` has no check for existing active/scheduled sales on the same services in an overlapping time window. An admin can create 5 conflicting sales on the same service. This is the **primary gap**.

2. **AC #1: Admin CRUD** — No `PUT` or `DELETE` endpoints for flash sales. No admin list-all endpoint (to see expired/inactive sales). No admin UI for managing flash sales.

3. **AC #1/#2: Customer-facing display** — `ServiceDetail.tsx` does NOT check for flash sales or show discounted pricing. Service listing cards do NOT show flash sale badges. The only customer-facing element is the homepage banner.

4. **Audit logging** — `FLASH_SALE_CREATED` enum value exists but is never used in any endpoint. No audit entries for create/update/delete.

5. **Tests** — No test file for flash sale CRUD, overlap prevention, or auth.

### Overlap Prevention Design

**The overlap logic must handle the `applies_to` field:**

| New Sale `applies_to` | Existing Sale `applies_to` | Overlap Condition |
|----------------------|---------------------------|-------------------|
| `"all"` | `"all"` | Always overlaps if time windows overlap |
| `"all"` | `"category"` | Always overlaps (all includes every category) |
| `"all"` | `"services"` | Always overlaps (all includes every service) |
| `"category"` | `"all"` | Always overlaps |
| `"category"` | `"category"` | Overlaps if same category AND time overlap |
| `"category"` | `"services"` | Overlaps if any service in existing is in new category — TOO COMPLEX, skip |
| `"services"` | `"all"` | Always overlaps |
| `"services"` | `"category"` | Skip cross-type check (too complex for v1) |
| `"services"` | `"services"` | Overlaps if any service_ids intersect AND time overlap |

**v1 simplification:** Check overlap within same `applies_to` type + check against `"all"` type. Cross-type overlaps (category vs services) deferred.

**Time overlap check:**
```python
# Two time windows [s1,e1] and [s2,e2] overlap when: s1 < e2 AND s2 < e1
FlashSale.starts_at < new_ends_at,
FlashSale.ends_at > new_starts_at,
```

### Data Model Reference

**FlashSale model** — See `backend/app/models/marketing.py` lines 183-236.

**Service model** (for service-specific sales):
```python
class Service(Base):
    __tablename__ = "services"
    id: Mapped[UUID]
    name: Mapped[str]
    category: Mapped[str]  # "mythic_plus", "raids", "pvp", "leveling", "achievements"
    is_active: Mapped[bool]
    price_eu: Mapped[int]  # Gold price per region
    price_us: Mapped[int]
```

**AuditAction enum** (`backend/app/models/audit.py`):
```python
class AuditAction(str, Enum):
    FLASH_SALE_CREATED = "flash_sale_created"  # Already exists
    # Add:
    FLASH_SALE_UPDATED = "flash_sale_updated"
    FLASH_SALE_DELETED = "flash_sale_deleted"
```

### Implementation Guidance

#### Gap 1: Overlap Prevention (AC #4)

```python
async def _check_flash_sale_overlap(
    db: AsyncSession,
    starts_at: datetime,
    ends_at: datetime,
    applies_to: str,
    category: str | None,
    service_ids: list[str] | None,
    exclude_sale_id: uuid.UUID | None = None,
) -> FlashSale | None:
    """Check for overlapping flash sales. Returns conflicting sale or None."""
    # Base: time overlap + active/not-expired
    conditions = [
        FlashSale.starts_at < ends_at,
        FlashSale.ends_at > starts_at,
        FlashSale.is_active == True,
    ]
    if exclude_sale_id:
        conditions.append(FlashSale.id != exclude_sale_id)

    # Scope overlap based on applies_to
    if applies_to == "all":
        # "all" conflicts with any other sale in the time window
        pass  # No additional filter needed
    elif applies_to == "category":
        # Conflicts with: other "all" sales, or same-category sales
        conditions.append(
            or_(
                FlashSale.applies_to == "all",
                and_(FlashSale.applies_to == "category", FlashSale.category == category),
            )
        )
    elif applies_to == "services":
        # Conflicts with: "all" sales, or sales with overlapping service_ids
        # For JSONB array overlap, use PostgreSQL-specific logic
        conditions.append(
            or_(
                FlashSale.applies_to == "all",
                # Same-service overlap via JSONB containment — handled in Python
            )
        )

    result = await db.execute(
        select(FlashSale).where(and_(*conditions)).limit(10)
    )
    candidates = list(result.scalars().all())

    # For "services" type: post-filter for JSONB array intersection
    if applies_to == "services" and service_ids:
        new_set = set(service_ids)
        for c in candidates:
            if c.applies_to == "all":
                return c
            if c.applies_to == "services" and c.service_ids:
                if new_set & set(c.service_ids):
                    return c
        return None

    return candidates[0] if candidates else None
```

Return 409 Conflict: `{"detail": "Overlapping flash sale exists", "conflicting_sale": {"id": "...", "name": "...", "starts_at": "...", "ends_at": "..."}}`

#### Gap 2: Admin CRUD Endpoints

Follow the bundle CRUD pattern exactly:

```python
# GET /marketing/flash-sales/all — admin only
@router.get("/flash-sales/all", response_model=dict)
async def get_all_flash_sales(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_admin_user)
):
    sales = await marketing_service.get_all_flash_sales(db)
    ...

# PUT /marketing/flash-sales/{sale_id} — admin only
@router.put("/flash-sales/{sale_id}", response_model=dict)
async def update_flash_sale(
    sale_id: str, data: FlashSaleUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_admin_user)
):
    # Overlap check (exclude self)
    # Update fields
    # Audit log (same transaction)
    ...

# DELETE /marketing/flash-sales/{sale_id} — admin only
@router.delete("/flash-sales/{sale_id}", response_model=dict)
async def delete_flash_sale(
    sale_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_admin_user)
):
    # Audit log (before delete, same transaction)
    ...
```

**Add `FlashSaleUpdate` schema:**
```python
class FlashSaleUpdate(BaseModel):
    name: Optional[str] = Field(None, max_length=200)
    description: Optional[str] = Field(None, max_length=2000)
    banner_image_url: Optional[str] = Field(None, max_length=500)
    discount_type: Optional[str] = Field(None, pattern="^(percentage|flat)$")
    discount_value: Optional[int] = Field(None, ge=0)
    applies_to: Optional[str] = Field(None, pattern="^(all|category|services)$")
    category: Optional[str] = Field(None, max_length=100)
    service_ids: Optional[list[str]] = None
    starts_at: Optional[datetime] = None
    ends_at: Optional[datetime] = None
    is_active: Optional[bool] = None
    max_uses: Optional[int] = Field(None, ge=0)
    show_on_homepage: Optional[bool] = None
    homepage_priority: Optional[int] = Field(None, ge=0)
```

#### Gap 3: Customer-Facing Flash Sale Display (AC #1, #2)

**In `ServiceDetail.tsx`:**
```typescript
// Fetch flash sale for this service
const { data: flashSaleData } = useQuery({
  queryKey: ['flashSale', serviceId],
  queryFn: () => marketingApi.getFlashSaleForService(serviceId, service?.category),
  enabled: !!serviceId && !!service,
})

// In price display:
{flashSale ? (
  <>
    <span className="line-through text-gray-400">{formatGold(originalPrice)}</span>
    <span className="text-red-500 font-bold">{formatGold(discountedPrice)}</span>
    <span className="bg-red-600 text-white text-xs px-2 py-0.5 rounded-full">
      {sale.discount_type === 'percentage' ? `${sale.discount_value}% OFF` : `${sale.discount_value.toLocaleString()}g OFF`}
    </span>
    <CountdownTimer endTime={sale.ends_at} />
  </>
) : (
  <span>{formatGold(originalPrice)}</span>
)}
```

**Extract `CountdownTimer` from FlashSaleBanner.tsx** into its own shared component at `frontend/src/components/CountdownTimer.tsx` so it can be reused in ServiceDetail, ServiceCard, and admin views.

**Calculate discounted price:**
```typescript
function getDiscountedPrice(originalPrice: number, sale: FlashSale): number {
  if (sale.discount_type === 'percentage') {
    return Math.floor(originalPrice * (1 - sale.discount_value / 100))
  }
  return Math.max(0, originalPrice - sale.discount_value)
}
```

#### Gap 4: Audit Logging

Follow the exact same-transaction pattern from Story 1.6:

```python
sale = await marketing_service.create_flash_sale(db=db, ..., commit=False)
db.add(AuditLog(
    user_id=current_user.id,
    user_name=current_user.discord_username,
    user_role=current_user.role.value,
    action=AuditAction.FLASH_SALE_CREATED,
    resource_type="flash_sale",
    resource_id=str(sale.id),
    resource_name=sale.name,
    details={"discount": f"{sale.discount_value}{'%' if sale.discount_type == 'percentage' else 'g'}",
             "applies_to": sale.applies_to, "starts_at": str(sale.starts_at), "ends_at": str(sale.ends_at)},
))
await db.commit()
await db.refresh(sale)
```

### Project Structure Notes

**Files to AUDIT (verify existing implementation):**
- `backend/app/models/marketing.py` — FlashSale model (lines 183-236)
- `backend/app/services/marketing_service.py` — Flash sale service methods (lines 254-331)
- `backend/app/routers/marketing.py` — Flash sale endpoints (lines 595-683)
- `frontend/src/components/FlashSaleBanner.tsx` — Homepage banner with countdown (112 lines)
- `frontend/src/services/api/marketing.ts` — FlashSale type and API methods

**Files to MODIFY:**
- `backend/app/services/marketing_service.py` — Add `get_all_flash_sales()`, `update_flash_sale()`, `delete_flash_sale()`, `commit` param on `create_flash_sale()`
- `backend/app/routers/marketing.py` — Add `GET /flash-sales/all`, `PUT /flash-sales/{id}`, `DELETE /flash-sales/{id}`, overlap check in `POST`, audit logging, `FlashSaleUpdate` schema
- `backend/app/models/audit.py` — Add `FLASH_SALE_UPDATED`, `FLASH_SALE_DELETED` enum values
- `frontend/src/pages/ServiceDetail.tsx` — Add flash sale price display with countdown
- `frontend/src/pages/admin/tabs/ServicesTab.tsx` — Add flash sale management section
- `frontend/src/services/api/marketing.ts` — Add `getAllFlashSales`, `updateFlashSale`, `deleteFlashSale`
- `frontend/src/components/FlashSaleBanner.tsx` — Extract CountdownTimer to shared component, import from new location

**Files to CREATE:**
- `frontend/src/components/CountdownTimer.tsx` — Shared countdown timer component (extracted from FlashSaleBanner)
- `backend/alembic/versions/012_flash_sale_audit_actions.py` — Migration for new audit action enum values
- `backend/tests/test_flash_sales.py` — Flash sale CRUD, overlap prevention, auth, audit tests
- `frontend/tests/flash-sales.spec.ts` — Playwright E2E tests for flash sale admin UI and service detail display

**Files to NOT TOUCH:**
- `backend/app/models/marketing.py` — FlashSale model is complete (no schema changes)
- `frontend/src/pages/Home.tsx` — FlashSaleBanner already imported and rendered
- `docker-compose.yml` — No infrastructure changes

### Architecture Compliance

**Tech Stack — Use EXACTLY:**
- React 19.2.4, react-router 7.13.0 (`import from 'react-router'`)
- TypeScript 5.9.3 (strict mode, no `any`)
- TanStack React Query 5.90.20
- Tailwind CSS 3.4.0 — no CSS modules, no `style={}`
- FastAPI 0.128, SQLAlchemy 2.0, Pydantic v2

**Frontend conventions:**
- Imports via barrel `'../services/api'` — never from subdirectories
- TanStack Query for ALL server state
- Component naming: `PascalCase`, `export default` at end
- No `useEffect` + `useState` for data fetching (except CountdownTimer which uses setInterval for real-time updates — acceptable)
- 44px minimum touch targets

**Backend conventions:**
- Async routes, `Depends(get_db)` for session injection
- `response_model=dict` on all flash sale endpoints (pattern already established)
- Enum values UPPERCASE in API responses
- `_utc_now_naive()` for all datetime writes — `datetime.now(timezone.utc).replace(tzinfo=None)`
- `exc_info=True` on all error logs
- `selectinload()` for relationships — never lazy loading

### Library & Framework Requirements

**TanStack Query patterns for admin flash sales:**
```typescript
// Flash sale list query
const { data: flashSales } = useQuery({
  queryKey: ['admin-flash-sales'],
  queryFn: () => marketingApi.getAllFlashSales(),
})

// Flash sale mutations with invalidation
const createFlashSaleMutation = useMutation({
  mutationFn: (data) => marketingApi.createFlashSale(data),
  onSuccess: () => {
    queryClient.invalidateQueries({ queryKey: ['admin-flash-sales'] })
    queryClient.invalidateQueries({ queryKey: ['flashSales'] })
  },
})
```

**SlidePanel pattern (from bundles — replicate for flash sales):**
```typescript
<SlidePanel isOpen={showFlashSaleForm} onClose={closeFlashSaleForm} title="Create Flash Sale" width="xl">
  <form onSubmit={handleFlashSaleSubmit}>
    {/* name, description, discount_type/value, applies_to, dates, etc. */}
  </form>
</SlidePanel>
```

**Audit logging pattern (from Story 1.6 — replicate for flash sales):**
```python
from app.models.audit import AuditLog, AuditAction

sale = await marketing_service.create_flash_sale(db=db, ..., commit=False)
db.add(AuditLog(
    user_id=admin.id,
    user_name=admin.discord_username,
    user_role=admin.role.value,
    action=AuditAction.FLASH_SALE_CREATED,
    resource_type="flash_sale",
    resource_id=str(sale.id),
    resource_name=sale.name,
    details={"discount": ..., "applies_to": ..., "starts_at": ..., "ends_at": ...},
))
await db.commit()
await db.refresh(sale)
```

### File Structure Requirements

**Existing admin shared components to USE (not recreate):**
- `frontend/src/components/admin/shared/SlidePanel.tsx` — Right-slide form panel
- `frontend/src/components/admin/shared/ConfirmAction.tsx` — Confirmation modal
- `frontend/src/components/admin/shared/DataTable.tsx` — Sortable table
- `frontend/src/components/admin/shared/useToast.ts` — Toast notification hook (supports 'success' | 'error' | 'warning')
- `frontend/src/components/admin/shared/ToastProvider.tsx` — Toast rendering with warning styling

### Testing Requirements

**Backend tests (pytest + pytest-asyncio) — `backend/tests/test_flash_sales.py`:**
- Use existing `conftest.py` fixtures (`client`, `db_session`, `admin_client`, `customer_client`)
- `base_url="http://localhost"` for httpx ASGITransport
- Test CRUD lifecycle: create flash sale → read → update → delete
- Test overlap prevention:
  - Two `applies_to="services"` sales with overlapping service_ids + time → 409
  - Two `applies_to="services"` sales with different service_ids → both succeed
  - Two `applies_to="all"` sales in overlapping time → 409
  - `applies_to="all"` + `applies_to="services"` in overlapping time → 409
  - Two `applies_to="category"` with same category + time → 409
  - Two `applies_to="category"` with different categories → both succeed
  - Non-overlapping time windows → both succeed
- Test automatic expiration: sale with past `ends_at` excluded from `GET /flash-sales`
- Test `GET /flash-sales/for-service/{id}` returns correct sale
- Test auth: non-admin users get 403 on create/update/delete
- Test audit log entries for create, update, delete
- NullPool isolation, schema reset per session

**Frontend tests (Playwright 1.58.1) — `frontend/tests/flash-sales.spec.ts`:**
- Use `page.route()` URL predicate pattern (hostname + pathname):
  ```typescript
  await page.route((url) => {
    return url.hostname === 'api.infinityboost.me' || url.pathname.startsWith('/api/');
  }, handler);
  ```
- Mock admin auth state
- Mock flash sale endpoints
- Test admin flash sale section renders in ServicesTab
- Test create form opens with all required fields
- Test flash sale cards display discount and time status
- Test service detail page shows flash sale pricing when active
- Test countdown timer renders

### Previous Story Intelligence (Story 1.6)

**Patterns established that MUST be followed:**
- `commit: bool = True` parameter on service methods for same-transaction audit logging
- Router calls with `commit=False`, adds AuditLog, commits once
- Change tracking with before/after diffs in audit details
- Playwright route mocking: use URL predicate, NOT glob patterns
- Warning toasts use `'warning'` type with yellow styling

**Code review findings from Story 1.6 to avoid repeating:**
- Never use `response_model=SchemaClass` on endpoints that return extra fields — use `response_model=dict` instead
- Always do `await db.flush()` before `db.refresh()` when reading back in-flight changes
- Quantity-aware calculations (not directly applicable here, but principle of thorough computation applies)
- Ensure `exc_info=True` on all error logs

### Git Intelligence

**Recent commits:**
1. `5ffa3aa` feat: implement story 1.6 — admin configure bundle packages with code review fixes
2. `a3b030c` feat: implement story 1.5 — admin manage service listings with code review fixes
3. `2448a47` feat: wire ReviewMarquee to live API data with fallback to hardcoded reviews
4. `0db50d4` fix: copy serve.json into dist directory where serve reads it
5. `74354df` fix: integrate booster/review components into homepage and prevent stale cache

**Patterns from recent commits:**
- Feature commits reference story number in message
- Code review fixes bundled into feature commit
- Audit logging pattern established and refined across stories 1.5 and 1.6
- Same-transaction pattern is the established standard

### Performance Guardrails

| Metric | Target | Approach |
|--------|--------|----------|
| Flash sale list API p95 | <200ms | Simple query with time filters, no joins needed |
| Flash sale for-service check p95 | <100ms | In-memory match after single query |
| Overlap check | <200ms | Index on (is_active, starts_at, ends_at), small result set |
| Admin flash sale list | <1s | `staleTime: 0`, `refetchOnMount: 'always'` |
| Countdown timer | 60fps | setInterval(1000), React state update |

### Security Checklist

- All write endpoints require `get_admin_user` — non-admin users get 403
- Flash sale data is public (read active only) but admin-only (write/read-all) — correct split
- Audit log captures admin identity for all flash sale mutations
- No secrets or environment-specific data in flash sale records
- Discount validation prevents negative values (Pydantic `ge=0`)
- Overlap prevention prevents conflicting promotions that could confuse customers
- Flash sale price calculation is read-only display — order pricing should apply the discount server-side

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Story 1.7] — AC, user story
- [Source: _bmad-output/planning-artifacts/architecture.md] — Tech stack, API patterns, audit logging
- [Source: _bmad-output/project-context.md] — Implementation rules, anti-patterns
- [Source: _bmad-output/implementation-artifacts/1-6-admin-configure-bundle-packages.md] — Previous story patterns, same-transaction audit, code review findings
- [Source: backend/app/models/marketing.py] — FlashSale model (lines 183-236)
- [Source: backend/app/services/marketing_service.py] — Flash sale service methods (lines 254-331)
- [Source: backend/app/routers/marketing.py] — Flash sale endpoints (lines 595-683), schemas (lines 99-133)
- [Source: backend/app/models/audit.py] — AuditAction enum (FLASH_SALE_CREATED at line 52)
- [Source: frontend/src/components/FlashSaleBanner.tsx] — Homepage banner with countdown (112 lines)
- [Source: frontend/src/services/api/marketing.ts] — FlashSale type (lines 34-50), API methods (lines 173-191)
- [Source: frontend/src/pages/ServiceDetail.tsx] — Service detail page (no flash sale display yet)
- [Source: frontend/src/pages/admin/tabs/ServicesTab.tsx] — Admin services/bundles tab (add flash sales section)

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

None

### Completion Notes List

- All 8 tasks (42 subtasks) completed
- Backend: overlap prevention, admin CRUD, audit logging, service methods
- Frontend: ServiceDetail flash sale display, ServiceCard badges, admin FlashSales section with SlidePanel form and ConfirmAction
- Shared CountdownTimer extracted from FlashSaleBanner
- Migration 012_flash_sale_audit_actions.py for new enum values
- 22 backend tests covering CRUD, overlap (7 scenarios), expiration, auth, audit
- 5 frontend E2E tests covering admin section, form, cards, detail pricing, countdown

### File List

**Backend (modified):**
- `backend/app/models/audit.py` — Added FLASH_SALE_UPDATED, FLASH_SALE_DELETED enum values
- `backend/app/services/marketing_service.py` — Added get_all_flash_sales(), update_flash_sale(), delete_flash_sale(); added commit param to create_flash_sale()
- `backend/app/routers/marketing.py` — Added FlashSaleUpdate schema, _check_flash_sale_overlap(), _flash_sale_dict(), GET /all, PUT, DELETE endpoints with audit

**Backend (created):**
- `backend/alembic/versions/012_flash_sale_audit_actions.py` — Migration for new audit enum values
- `backend/tests/test_flash_sales.py` — 22 tests across 6 test classes

**Frontend (modified):**
- `frontend/src/pages/ServiceDetail.tsx` — Flash sale query, discounted price display, countdown timer
- `frontend/src/pages/Services.tsx` — Flash sale query, getFlashSaleForService helper, discounted price on ServiceCards
- `frontend/src/components/ServiceCard.tsx` — Flash sale badge and discounted price display
- `frontend/src/components/FlashSaleBanner.tsx` — Refactored to use shared CountdownTimer
- `frontend/src/services/api/marketing.ts` — Added getAllFlashSales, updateFlashSale, deleteFlashSale
- `frontend/src/pages/admin/tabs/ServicesTab.tsx` — Flash sales section, mutations, SlidePanel form, ConfirmAction

**Frontend (created):**
- `frontend/src/components/CountdownTimer.tsx` — Shared countdown timer component
- `frontend/tests/flash-sales.spec.ts` — 5 Playwright E2E tests

## Senior Developer Review

**Review Status:** COMPLETE (code review fixes applied)

**Code Review Findings (3 issues found, all fixed):**
1. **Critical: Response format mismatch** — Create/update endpoints returned `{id, message}` but tests expected `{flash_sale: {...}}`. Fixed: endpoints now return full sale data via `_flash_sale_dict()`.
2. **Critical: tz-aware vs tz-naive datetime** — `FlashSale.is_available()` and `time_remaining_seconds()` used `datetime.now(timezone.utc)` (tz-aware) but DB columns are TIMESTAMP WITHOUT TIME ZONE (naive). Fixed: use `.replace(tzinfo=None)`.
3. **Important: No percentage cap** — `discount_value` accepted values > 100 for percentage type. Fixed: added `model_validator` on both `FlashSaleCreate` and `FlashSaleUpdate`.

All 4 acceptance criteria addressed:
1. **AC #1 (Creation & Application):** Admin can create flash sales via SlidePanel form. Discount applied immediately. Original and sale prices displayed.
2. **AC #2 (Customer-Facing Display):** CountdownTimer on ServiceDetail and homepage banner. ServiceCard shows discount badge with crossed-out price.
3. **AC #3 (Automatic Expiration):** Server-side time filtering — expired sales excluded from active endpoint. No manual intervention needed.
4. **AC #4 (Overlap Prevention):** `_check_flash_sale_overlap()` checks time windows + scope (all/category/services). Returns 409 with conflicting sale details.
