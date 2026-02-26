# Phase 15 Context: Database Schema & Tier Engine

## Decisions

### 1. Tier Thresholds & Rates
- **Thresholds**:
  - **BRONZE**: 0 gold generated (25% rate)
  - **SILVER**: 1,000,000 gold generated (27% rate)
  - **GOLD**: 2,500,000 gold generated (30% rate)
  - **PLATINUM**: 5,000,000 gold generated (33% rate)
  - **DIAMOND**: 10,000,000 gold generated (35% rate)
- **Scope**: Rates are **Global**. They apply to all service categories equally.
- **Mid-period rank-ups**: Promotions apply immediately to new orders, but existing in-flight orders are handled per the Snapshot Logic below.

### 2. Snapshot Timing & Logic
- **Freeze Point**: The commission rate is frozen at the moment of **Confirmation** (when an admin confirms the order/payment).
- **Price Edits**: If an admin edits the gold total of an order *after* confirmation, the system should **recalculate** the cut using the snapshot rate to ensure the advertiser gets their fair percentage of the updated total.
- **Storage**: Store the **Percentage** (e.g., 0.30) as a numeric/decimal value on the order record.

### 3. Gold Accumulation & History
- **Progress Rules**: Only orders with the status **Completed** contribute to the advertiser's lifetime gold total.
- **Refunds**: **Strict Accounting** — If an order is refunded, the gold amount must be deducted from the advertiser's lifetime total. This can result in a tier demotion if the total falls below the threshold.
- **Initialization**: **All-time History** — The data initialization script must sum all historical "Completed" orders for each user to determine their starting tier for the new system.

### 4. Precision & Admin Overrides
- **Precision**: Rates are stored and displayed as **Whole Percentages** (25, 27, 30, etc.).
- **Overrides**: **Manual Lock** — If an admin manually sets a user's tier, the automated Tier Engine is **disabled** for that user. This allows for permanent partner status or specific negotiated rates that bypass the gold-threshold logic.

## Deferred Ideas
*None at this time.*

## Next Steps
1. **Research Phase 15**: Downstream agents will use these decisions to finalize the database schema (SQLAlchemy) and Tier Engine logic.
2. **Plan Phase 15**: Create specific execution tasks based on these locked decisions.
