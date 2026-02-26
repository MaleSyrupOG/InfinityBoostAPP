# Phase Research: Database Schema & Tier Engine

**Phase:** 15
**Goal:** Establish the data foundation and core calculation logic for the tiered system.
**Status:** COMPLETE

## 1. Technical Strategy

### Data Modeling
- **AdvertiserTier Enum**: Use a standard Python `Enum` to define ranks: `BRONZE`, `SILVER`, `GOLD`, `PLATINUM`, `DIAMOND`.
- **User Extensions**: 
  - `total_gold_advertised`: `BigInteger` (PostgreSQL `BIGINT`) to prevent overflow.
  - `advertiser_tier`: `Enum` with a default of `BRONZE`.
  - `is_tier_locked`: `Boolean` to support manual admin overrides that bypass the auto-engine.
- **Order Extensions**:
  - `commission_rate_snapshot`: `Numeric(5, 4)` to store rates (e.g., 0.2500). This ensures historical immutability.
  - `advertiser_payout`: `BigInteger` for the calculated gold amount.

### Tier Engine Logic
- **Business Rules (Locked)**:
  - 10,000,000 gold cap for Diamond.
  - Thresholds: Silver (1M), Gold (2.5M), Platinum (5M).
  - Rates: 25% to 35% range.
- **Atomicity**: Use SQLAlchemy `F` expressions (e.g., `User.total_gold_advertised + delta`) within the same transaction as the order completion to prevent race conditions.
- **Strict Accounting**: Deduct gold on refunds, which may trigger a demotion unless `is_tier_locked` is True.

## 2. Integration Points

### Order Confirmation Flow
- **Snapshot Point**: The rate is frozen at **Confirmation**.
- **Wiring**: The `OrderService` must call `TierEngine` during the status transition to `confirmed`.
- **Recalculation**: If an admin edits the gold total of a confirmed order, the engine must recalculate the `advertiser_payout` using the *existing* snapshot rate.

### Initialization Strategy
- **All-time History**: A standalone migration script will calculate `SUM(total_gold)` for all completed orders per user to set the initial starting point.

## 3. Potential Pitfalls

| Pitfall | Mitigation |
|---------|------------|
| **Floating Point Drift** | Use `decimal.Decimal` and PostgreSQL `Numeric` for rates; never use floats for gold. |
| **Race Conditions** | Ensure gold increments are atomic in the DB (`UPDATE SET gold = gold + X`). |
| **Historical Drift** | Always use the `commission_rate_snapshot` from the order for payout math, never the user's current tier. |
| **Notification Storm** | Disable Discord webhooks during the initial data backfill script. |

## 4. Verification Plan

- **Unit Tests**: Test `TierEngine` boundary cases (e.g., exactly 1,000,000 gold).
- **Integration Test**: Verify that moving an order to `confirmed` automatically populates the snapshot.
- **Concurrency Test**: Simulate simultaneous order completions to verify gold accumulation is accurate.
