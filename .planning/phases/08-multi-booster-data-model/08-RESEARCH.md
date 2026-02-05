# Phase 8: Multi-Booster Data Model - Research

**Researched:** 2026-02-05
**Domain:** SQLAlchemy 2.0 schema extension, Alembic migration, junction table design, state machine
**Confidence:** HIGH

## Summary

This phase extends the existing order/service/user schema to support orders requiring multiple boosters (Mythic+ dungeons, 3v3 PvP, raids). The primary work is a new `order_boosters` junction table, new columns on `services` and `users`, new enum types for WoW roles and assembly states, a group assembly service layer, and dual-write logic in both the bot router and admin/orders routers.

The codebase already follows consistent patterns: SQLAlchemy 2.0 declarative with `mapped_column`, PostgreSQL enums created manually in Alembic with `create_type=False`, JSONB for flexible structured data, naive UTC datetimes throughout, and `_utc_now_naive()` helpers. This phase adds to these patterns without breaking them.

**Primary recommendation:** Use the association object pattern (not `secondary`) for `OrderBooster` since it carries its own columns (role, status, payout_amount). Lead booster should get an `OrderBooster` record with `role='lead'` rather than being tracked separately -- this makes queries uniform. Role templates should be stored as a JSONB column on `services` to avoid a separate table for what is essentially configuration data.

## Standard Stack

No new libraries needed. This phase uses existing dependencies only.

### Core
| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| SQLAlchemy | 2.0 | ORM models, relationships, queries | Already in stack |
| Alembic | 1.18 | Schema migrations | Already in stack |
| FastAPI | 0.128 | API endpoints | Already in stack |
| Pydantic | 2.x | Request/response schemas | Already in stack |
| asyncpg | 0.31+ | PostgreSQL driver | Already in stack |

### Supporting
| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| PostgreSQL JSONB | native | Role templates, booster capabilities | Flexible structured config data |
| PostgreSQL ENUM | native | WoW roles, assembly status, booster status | Constrained value sets |
| PostgreSQL ARRAY | native | Booster WoW role capabilities | Simple list on user profile |

### Alternatives Considered
| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| JSONB for role templates | Separate `service_role_templates` table | Table is cleaner for complex queries but overkill for static config; JSONB is simpler and matches existing `choices` pattern on `ServiceOption` |
| PostgreSQL ARRAY for booster roles | JSONB array | ARRAY has native `@>` containment operator; JSONB also works but ARRAY is more idiomatic for simple string lists. However, the codebase already uses JSONB for all structured data (no ARRAY columns exist). Use JSONB for consistency. |
| New enum for assembly state | Extend OrderStatus enum | Extending OrderStatus would pollute single-booster flow; separate `assembly_status` column is cleaner |

## Architecture Patterns

### Recommended Project Structure

No new directories needed. New files slot into existing structure:

```
backend/app/
  models/
    order.py          # Add OrderBooster model, WoW role enum, assembly status enum, booster status enum
  schemas/
    order.py          # Add OrderBooster schemas, extend OrderResponse
    service.py        # Extend ServiceResponse/ServiceCreate with booster fields
    user.py           # Extend UserResponse with booster WoW roles
  services/
    assembly_service.py  # NEW: Group assembly state machine logic
  routers/
    bot.py            # Modify end-roll to dual-write OrderBooster record
    orders.py         # Modify complete_order, add assembly endpoints
    admin.py          # Modify assign_booster to dual-write
backend/
  alembic/versions/
    002_multi_booster.py  # NEW: Single migration for all schema changes
```

### Pattern 1: Association Object (OrderBooster)

**What:** A full ORM model for the order-booster junction, not a secondary table.
**When to use:** When the junction carries its own data (role, status, payout_amount).

```python
# Follows existing codebase pattern: UUID PKs, _utc_now_naive defaults, Enum columns
class BoosterRole(str, enum.Enum):
    """WoW-specific roles for group composition."""
    LEAD = "lead"        # Group leader (management role)
    TANK = "tank"
    HEALER = "healer"
    MDPS = "mdps"        # Melee DPS
    RDPS = "rdps"        # Ranged DPS

class OrderBoosterStatus(str, enum.Enum):
    """Lifecycle of a booster's participation in an order."""
    INVITED = "invited"
    ACCEPTED = "accepted"
    ACTIVE = "active"
    COMPLETED = "completed"
    DECLINED = "declined"  # Terminal from invited

class AssemblyStatus(str, enum.Enum):
    """Group assembly states for multi-booster orders."""
    ASSEMBLING = "assembling"  # Waiting for full group
    READY = "ready"            # All slots filled
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"

class OrderBooster(Base):
    __tablename__ = "order_boosters"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("orders.id", ondelete="CASCADE"), index=True
    )
    booster_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), index=True
    )
    role: Mapped[BoosterRole] = mapped_column(Enum(BoosterRole))
    status: Mapped[OrderBoosterStatus] = mapped_column(
        Enum(OrderBoosterStatus), default=OrderBoosterStatus.INVITED
    )
    payout_amount: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    invited_at: Mapped[datetime] = mapped_column(DateTime, default=_utc_now_naive)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # Relationships
    order: Mapped["Order"] = relationship("Order", back_populates="order_boosters")
    booster: Mapped["User"] = relationship("User")

    # Unique constraint: one booster per order
    __table_args__ = (
        UniqueConstraint("order_id", "booster_id", name="uq_order_booster"),
    )
```

### Pattern 2: Service Booster Configuration (JSONB columns)

**What:** New columns on `services` for multi-booster configuration.
**When to use:** `default_boosters_required` and `role_template` on Service model.

```python
# Added to Service model
default_boosters_required: Mapped[int] = mapped_column(default=1)
role_template: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
# Example role_template value:
# {"tank": 1, "healer": 1, "dps": 2}
# Where "dps" means either mdps or rdps (flexible fill)
# For raids: None (admin sets per order)
```

### Pattern 3: Assembly State on Order

**What:** New column on `orders` tracking group assembly status.
**When to use:** Multi-booster orders only. NULL for single-booster orders.

```python
# Added to Order model
assembly_status: Mapped[AssemblyStatus | None] = mapped_column(
    Enum(AssemblyStatus), nullable=True, default=None, index=True
)
assembly_timeout_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
required_boosters: Mapped[int] = mapped_column(default=1)
role_template_override: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
# role_template_override: for raids where admin sets custom composition per order
```

### Pattern 4: Booster WoW Role Profile

**What:** New JSONB column on `users` listing WoW roles they can play.
**When to use:** For recruitment filtering in Phase 9.

```python
# Added to User model
wow_roles: Mapped[list | None] = mapped_column(JSONB, nullable=True)
# Example: ["tank", "mdps"]
# Only used for booster-role users; NULL for customers/advertisers
```

### Pattern 5: Dual-Write Logic

**What:** When assigning booster via roll or admin, write to both `Order.booster_id` AND create `OrderBooster` record.
**When to use:** Both assignment code paths (bot end-roll, admin assign).

```python
# In bot_end_roll and admin assign_booster:
# 1. Set order.booster_id = winner.id (backward compat)
# 2. Create OrderBooster record with role=BoosterRole.LEAD
# 3. For multi-booster: set order.assembly_status = AssemblyStatus.ASSEMBLING
# 4. For single-booster: leave assembly_status as None (skip assembly)
async def assign_lead_booster(db: AsyncSession, order: Order, booster_id: uuid.UUID):
    order.booster_id = booster_id  # Backward compat
    order_booster = OrderBooster(
        order_id=order.id,
        booster_id=booster_id,
        role=BoosterRole.LEAD,
        status=OrderBoosterStatus.ACCEPTED,
        accepted_at=_utc_now_naive(),
    )
    db.add(order_booster)
    if order.required_boosters > 1:
        order.assembly_status = AssemblyStatus.ASSEMBLING
```

### Anti-Patterns to Avoid

- **Extending OrderStatus enum with assembly states:** Mixing assembly states into OrderStatus creates confusing state combinations. Keep assembly_status as a separate concern on the Order model.
- **Using relationship(secondary=...) for OrderBooster:** Cannot carry per-row data (role, status, payout). Must use the association object pattern.
- **Removing booster_id from Order:** This column is referenced by 15+ router methods, bot endpoints, queries, and frontend code. Keep it for backward compatibility; it always points to the lead booster.
- **Storing role template in a separate table:** Over-normalized for what is simple JSON config with 2-5 entries per service. JSONB matches existing patterns (ServiceOption.choices, selected_options).
- **Making assembly_status NOT NULL:** Single-booster orders should have NULL assembly_status to clearly indicate they skip assembly entirely.

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Enum creation in Alembic | Manual raw SQL for each enum | `postgresql.ENUM(...).create(op.get_bind(), checkfirst=True)` pattern | Already established in 001_baseline; consistent, handles idempotency |
| Data backfill of existing orders | Complex Python loop in migration | `op.execute("INSERT INTO order_boosters ... SELECT ... FROM orders WHERE booster_id IS NOT NULL")` | Efficient, atomic, already inside Alembic transaction |
| Assembly state transitions | Ad-hoc if/else checks in routers | Dedicated `AssemblyService` class with explicit transition methods | State machines need centralized validation to prevent invalid transitions |
| Booster count per service | Hardcoded category-to-count mapping | `Service.default_boosters_required` column with admin override on Order | Decouples business logic from code; admin-configurable |

## Common Pitfalls

### Pitfall 1: asyncpg Naive Datetime Requirement
**What goes wrong:** Any new DateTime column default using `datetime.now(timezone.utc)` produces tz-aware datetimes that asyncpg rejects for TIMESTAMP WITHOUT TIME ZONE columns.
**Why it happens:** Python's `datetime.now(timezone.utc)` returns aware datetimes; PostgreSQL TIMESTAMP WITHOUT TIME ZONE expects naive.
**How to avoid:** Use `_utc_now_naive()` for all model defaults and runtime comparisons. The codebase already has this helper in `order.py` and `user.py`; import it or define it in the new model file.
**Warning signs:** `asyncpg.exceptions.InterfaceError: cannot use a datetime-aware object` at runtime.

### Pitfall 2: PostgreSQL Enum Type Creation Order in Alembic
**What goes wrong:** Migration fails if a column references an enum type that hasn't been created yet.
**Why it happens:** Alembic processes columns in table creation order, but enum types must exist before any column uses them.
**How to avoid:** Create all new enum types at the top of `upgrade()` before any `op.create_table()` or `op.add_column()` calls. This matches the pattern in `001_baseline.py`.
**Warning signs:** `sqlalchemy.exc.ProgrammingError: type "boosterrole" does not exist`.

### Pitfall 3: Dual-Write Ordering with Existing Commit Patterns
**What goes wrong:** OrderBooster record is created but order.booster_id is not set (or vice versa), leaving data inconsistent.
**Why it happens:** The existing `get_db()` dependency commits at session teardown. If an exception occurs between the two writes, partial state persists.
**How to avoid:** Both writes (order.booster_id + OrderBooster) must happen in the same session flush. Use `db.flush()` after both writes, not between them. The session-level commit in `get_db()` handles the final commit.
**Warning signs:** Orders with `booster_id` set but no matching `order_boosters` record, or vice versa.

### Pitfall 4: Adding NOT NULL Columns to Existing Tables
**What goes wrong:** `ALTER TABLE ADD COLUMN ... NOT NULL` fails on tables with existing rows unless a default is provided.
**Why it happens:** PostgreSQL cannot add a NOT NULL column without knowing what value to assign to existing rows.
**How to avoid:** Either: (a) add column as nullable, backfill, then alter to NOT NULL; or (b) add with `server_default` which PostgreSQL applies to existing rows atomically. For `required_boosters` on orders, use `server_default="1"`.
**Warning signs:** `ERROR: column "required_boosters" of relation "orders" contains null values`.

### Pitfall 5: Enum Value Naming in PostgreSQL vs. Python
**What goes wrong:** Python enum value does not match the PostgreSQL enum type value, causing lookups to fail.
**Why it happens:** Python `Enum("LEAD", "TANK")` creates uppercase values, but PostgreSQL enum creation may use lowercase. The codebase uses lowercase string values consistently (e.g., `OrderStatus.PENDING = "pending"`).
**How to avoid:** Follow the codebase convention: use lowercase string values in Python enum classes, and match them exactly in the Alembic enum creation.
**Warning signs:** `DataError: invalid input value for enum boosterrole: "LEAD"`.

### Pitfall 6: Test Schema Reset with New Enum Types
**What goes wrong:** Tests fail on second run because enum types persist across DROP TABLE statements.
**Why it happens:** PostgreSQL enum types are global to the schema; `metadata.drop_all()` only drops tables, not types.
**How to avoid:** The test conftest already uses `DROP SCHEMA public CASCADE` + `CREATE SCHEMA public` which handles this correctly. No changes needed to test infrastructure.
**Warning signs:** `DuplicateObject: type "boosterrole" already exists` during test setup.

### Pitfall 7: Backfill Creates Wrong Number of OrderBooster Records
**What goes wrong:** The migration backfill inserts duplicate records or misses orders with NULL booster_id.
**Why it happens:** Missing WHERE clause filters or incorrect join logic.
**How to avoid:** Backfill SQL must: (1) only target orders where `booster_id IS NOT NULL`, (2) use `INSERT ... SELECT` with proper deduplication, (3) set `role='lead'` and `status` based on order status.
**Warning signs:** Unique constraint violation on `(order_id, booster_id)` or orphaned OrderBooster records.

## Code Examples

### Example 1: Alembic Migration - Create New Enum Types

```python
# Source: Pattern from 001_baseline.py in this codebase
def upgrade() -> None:
    # Create new enum types FIRST
    boosterrole_enum = postgresql.ENUM(
        "lead", "tank", "healer", "mdps", "rdps",
        name="boosterrole", create_type=False,
    )
    boosterrole_enum.create(op.get_bind(), checkfirst=True)

    orderboosterstatus_enum = postgresql.ENUM(
        "invited", "accepted", "active", "completed", "declined",
        name="orderboosterstatus", create_type=False,
    )
    orderboosterstatus_enum.create(op.get_bind(), checkfirst=True)

    assemblystatus_enum = postgresql.ENUM(
        "assembling", "ready", "in_progress", "completed",
        name="assemblystatus", create_type=False,
    )
    assemblystatus_enum.create(op.get_bind(), checkfirst=True)
```

### Example 2: Alembic Migration - Create Junction Table

```python
    # Create order_boosters junction table
    op.create_table(
        "order_boosters",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("order_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("orders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("booster_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("users.id"), nullable=False),
        sa.Column("role", boosterrole_enum, nullable=False),
        sa.Column("status", orderboosterstatus_enum, nullable=False),
        sa.Column("payout_amount", sa.BigInteger(), nullable=True),
        sa.Column("invited_at", sa.DateTime(), nullable=False),
        sa.Column("accepted_at", sa.DateTime(), nullable=True),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("order_id", "booster_id", name="uq_order_booster"),
    )
    op.create_index("ix_order_boosters_order_id", "order_boosters", ["order_id"])
    op.create_index("ix_order_boosters_booster_id", "order_boosters", ["booster_id"])
```

### Example 3: Alembic Migration - Add Columns to Existing Tables

```python
    # Add multi-booster columns to orders
    op.add_column("orders", sa.Column(
        "assembly_status", assemblystatus_enum, nullable=True
    ))
    op.add_column("orders", sa.Column(
        "assembly_timeout_at", sa.DateTime(), nullable=True
    ))
    op.add_column("orders", sa.Column(
        "required_boosters", sa.Integer(), nullable=False, server_default="1"
    ))
    op.add_column("orders", sa.Column(
        "role_template_override", postgresql.JSONB(), nullable=True
    ))
    op.create_index("ix_orders_assembly_status", "orders", ["assembly_status"])

    # Add multi-booster columns to services
    op.add_column("services", sa.Column(
        "default_boosters_required", sa.Integer(), nullable=False, server_default="1"
    ))
    op.add_column("services", sa.Column(
        "role_template", postgresql.JSONB(), nullable=True
    ))

    # Add WoW roles to users (booster profile)
    op.add_column("users", sa.Column(
        "wow_roles", postgresql.JSONB(), nullable=True
    ))
```

### Example 4: Alembic Migration - Backfill Existing Orders

```python
    # Backfill: create OrderBooster records for existing assigned orders
    op.execute("""
        INSERT INTO order_boosters (id, order_id, booster_id, role, status, invited_at, accepted_at, completed_at)
        SELECT
            gen_random_uuid(),
            o.id,
            o.booster_id,
            'lead',
            CASE
                WHEN o.status = 'completed' THEN 'completed'
                WHEN o.status IN ('in_progress', 'rolling') THEN 'active'
                ELSE 'accepted'
            END,
            o.created_at,
            o.created_at,
            o.completed_at
        FROM orders o
        WHERE o.booster_id IS NOT NULL
    """)
```

### Example 5: Assembly Service State Machine

```python
# Source: Codebase pattern from operations_service.py
class AssemblyService:
    """Manages group assembly state machine for multi-booster orders."""

    VALID_TRANSITIONS: dict[AssemblyStatus, list[AssemblyStatus]] = {
        AssemblyStatus.ASSEMBLING: [AssemblyStatus.READY],
        AssemblyStatus.READY: [AssemblyStatus.ASSEMBLING, AssemblyStatus.IN_PROGRESS],
        AssemblyStatus.IN_PROGRESS: [AssemblyStatus.COMPLETED],
    }

    async def transition_assembly(
        self, db: AsyncSession, order: Order, new_status: AssemblyStatus
    ) -> Order:
        if order.assembly_status is None:
            raise ValueError("Order does not use group assembly")
        if new_status not in self.VALID_TRANSITIONS.get(order.assembly_status, []):
            raise ValueError(
                f"Cannot transition from {order.assembly_status.value} to {new_status.value}"
            )
        order.assembly_status = new_status
        return order

    async def check_group_ready(self, db: AsyncSession, order: Order) -> bool:
        """Check if all required booster slots are filled."""
        from sqlalchemy import func, select
        count = await db.execute(
            select(func.count(OrderBooster.id)).where(
                OrderBooster.order_id == order.id,
                OrderBooster.status.in_([
                    OrderBoosterStatus.ACCEPTED,
                    OrderBoosterStatus.ACTIVE,
                ])
            )
        )
        filled = count.scalar() or 0
        return filled >= order.required_boosters
```

### Example 6: Dual-Write in Bot End-Roll

```python
# Applied to existing bot_end_roll endpoint pattern
# After determining roll winner:
order.booster_id = winner.id           # Existing logic (backward compat)
order.roll_winner_id = winner.id       # Existing logic

# NEW: Create OrderBooster record for lead
order_booster = OrderBooster(
    order_id=order.id,
    booster_id=winner.id,
    role=BoosterRole.LEAD,
    status=OrderBoosterStatus.ACTIVE,
    invited_at=_utc_now_naive(),
    accepted_at=_utc_now_naive(),
)
db.add(order_booster)

# NEW: Set assembly state for multi-booster orders
if order.required_boosters > 1:
    order.assembly_status = AssemblyStatus.ASSEMBLING
    order.status = OrderStatus.CONFIRMED  # Don't go to IN_PROGRESS yet
else:
    order.status = OrderStatus.IN_PROGRESS  # Existing behavior
    order.started_at = _utc_now_naive()
```

## Claude's Discretion Recommendations

Based on thorough analysis of the codebase, here are concrete recommendations for each discretionary area:

### Lead Booster: Gets an OrderBooster Record (RECOMMENDED)

**Decision:** Lead booster gets an `OrderBooster` record with `role='lead'`.

**Rationale:**
- Uniform queries: `SELECT * FROM order_boosters WHERE order_id = X` returns ALL participants including lead
- No special-case logic for "is this the lead?" -- just check the role column
- Payout calculations work the same way for all participants
- The `Order.booster_id` still points to lead for backward compatibility

### Role Template: JSONB Column on Service (RECOMMENDED)

**Decision:** Store as `role_template JSONB` column on `services` table.

**Rationale:**
- Matches existing JSONB patterns (ServiceOption.choices, Order.selected_options)
- Simple structure: `{"tank": 1, "healer": 1, "dps": 2}` -- no need for normalized table
- Only 7 service categories, most with identical templates
- Admin can view/edit alongside other service config
- For raids: role_template is NULL on service; `role_template_override` is set per order by admin

### Backfill Strategy: Single INSERT...SELECT in Migration (RECOMMENDED)

**Decision:** Use a single `INSERT INTO order_boosters SELECT ... FROM orders WHERE booster_id IS NOT NULL` in the Alembic migration.

**Rationale:**
- Atomic: runs inside Alembic's transaction
- Fast: no Python loop, pure SQL
- Maps order status to OrderBooster status correctly
- Sets role to 'lead' for all backfilled records (existing orders are single-booster)
- Uses `gen_random_uuid()` (PostgreSQL built-in) for UUIDs

### booster_id Column: Keep Permanently (RECOMMENDED)

**Decision:** Keep `Order.booster_id` permanently; do NOT deprecate.

**Rationale:**
- 15+ existing code paths reference `Order.booster_id` directly
- It always points to the lead booster, which is the single most-queried booster per order
- Removing it would require rewriting queries across bot.py, orders.py, admin.py, operations_service.py, and all tests
- Read queries that just need "who is the lead" stay fast (indexed FK lookup vs. junction table join)
- Cost of keeping it: one extra write on assignment (trivial)

### Read Compatibility: booster_id = Lead Booster (RECOMMENDED)

**Decision:** For multi-booster orders, `Order.booster_id` always equals the lead booster's user ID.

**Rationale:**
- All existing frontend/bot code that reads `booster_id` continues to work
- "Who is the booster?" in single-booster context always means "the lead"
- No behavioral change for existing orders

### API Design: Dual-Write in Existing Endpoints + New Assembly Endpoints (RECOMMENDED)

**Decision:**
1. Existing endpoints (`admin/orders/{id}/assign`, `bot/orders/{order_number}/end-roll`) get dual-write logic added
2. New endpoints for assembly operations: `POST /orders/{id}/assembly/approve`, `GET /orders/{id}/boosters`
3. No new endpoints for single-booster flow changes

**Rationale:**
- Minimal API surface change for existing consumers
- New endpoints only for genuinely new operations (assembly management)
- Bot and admin dashboard continue to call the same endpoints

### Deployment Safety: Single Migration, Backward-Compatible (RECOMMENDED)

**Decision:** Single Alembic migration that:
1. Creates new enum types
2. Creates `order_boosters` table
3. Adds nullable columns to `orders`, `services`, `users`
4. Backfills `order_boosters` from existing `orders.booster_id`
5. All new columns have `server_default` or are nullable

**Rationale:**
- All new columns are nullable or have server_default, so existing INSERTs still work
- The backfill runs inside the migration transaction
- If migration fails, it rolls back completely
- Application code with dual-write can be deployed before or after migration (new code writes to both; old code only writes booster_id which still works)
- No downtime required: migration adds tables/columns; doesn't modify existing data types or constraints

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| Booster as single FK on Order | Junction table + FK (dual-write) | Phase 8 | Multi-booster support while keeping backward compat |
| Service has no booster count | Service.default_boosters_required | Phase 8 | Different services define their own team sizes |
| Order has one status track | Order has status + assembly_status | Phase 8 | Separate concerns: order lifecycle vs. group assembly |

**No deprecations in this phase.** `Order.booster_id` is kept permanently.

## Open Questions

1. **Assembly timeout default value**
   - What we know: Must be configurable, admin gets notified on expiry
   - What's unclear: What is a reasonable default? 30 minutes? 2 hours? Depends on service type.
   - Recommendation: Store as a column on the order (set from service config or admin override). Default to 60 minutes. Can be adjusted after launch.

2. **DPS role granularity in templates**
   - What we know: Roles are tank, healer, mdps, rdps, lead
   - What's unclear: Should role templates distinguish mdps/rdps or use generic "dps"? Mythic+ composition may need specific ranged/melee balance.
   - Recommendation: Use "dps" in templates (meaning either mdps or rdps), and let the lead booster assign specific roles during recruitment (Phase 9). Template only enforces count, not specific DPS subtype. This keeps templates simple and flexible.

3. **Partial group state recovery**
   - What we know: If a booster is removed, group reverts to ASSEMBLING
   - What's unclear: Edge case where multiple boosters are removed simultaneously
   - Recommendation: The `check_group_ready` method simply counts accepted boosters vs. required. Any removal triggers recount. No special multi-removal logic needed.

## Sources

### Primary (HIGH confidence)
- Codebase direct inspection: `backend/app/models/order.py`, `service.py`, `user.py`, `__init__.py`
- Codebase direct inspection: `backend/app/routers/bot.py`, `orders.py`, `admin.py`
- Codebase direct inspection: `backend/app/services/operations_service.py`, `order_service.py`
- Codebase direct inspection: `backend/alembic/versions/001_baseline.py`, `alembic/env.py`
- Codebase direct inspection: `backend/app/schemas/order.py`, `service.py`, `user.py`
- Codebase direct inspection: `backend/tests/conftest.py`, `test_orders.py`
- [SQLAlchemy 2.0 Basic Relationship Patterns](https://docs.sqlalchemy.org/en/20/orm/basic_relationships.html) - Association object pattern
- [SQLAlchemy 2.0 PostgreSQL Dialect](https://docs.sqlalchemy.org/en/20/dialects/postgresql.html) - JSONB, ENUM, ARRAY

### Secondary (MEDIUM confidence)
- [Alembic 1.18 Operation Reference](https://alembic.sqlalchemy.org/en/latest/ops.html) - op.execute, op.add_column
- [Alembic Cookbook - Data Migrations](https://alembic.sqlalchemy.org/en/latest/cookbook.html) - Backfill patterns
- [PostgreSQL Enum Types with SQLModel and Alembic](https://shekhargulati.com/2025/01/12/postgresql-enum-types-with-sqlmodel-and-alembic/) - Enum creation patterns
- [Handling Data in Alembic Migrations](https://hevalhazalkurt.com/blog/handling-data-in-alembic-migrations-when-schema-changes-arent-enough/) - INSERT...SELECT backfill

### Tertiary (LOW confidence)
- None. All findings are verified against codebase patterns and official documentation.

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH - No new dependencies; all patterns verified in existing codebase
- Architecture: HIGH - Junction table, JSONB, enum patterns all exist in codebase already; this extends them
- Pitfalls: HIGH - asyncpg datetime, enum creation, NOT NULL columns all verified from Phase 7 lessons learned and codebase inspection
- Migration: HIGH - 001_baseline.py provides exact template for enum creation, table creation, and column addition
- Dual-write: HIGH - All code paths (bot.py, orders.py, admin.py) inspected; exact insertion points identified
- Assembly state machine: MEDIUM - Logic is new; follows operations_service.py patterns but untested

**Research date:** 2026-02-05
**Valid until:** 2026-03-07 (30 days - stable stack, no expected breaking changes)
