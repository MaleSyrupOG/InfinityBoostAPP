# Requirements: v2.1 Advertiser Tier System

## 1. Backend Foundation (CORE)

- [ ] **CORE-01**: Add `advertiser_tier` (Enum) and `total_gold_advertised` (BigInt) columns to `User` model.
- [ ] **CORE-02**: Add `commission_rate_snapshot` (Numeric) column to `Order` model to preserve historical rates.
- [ ] **CORE-03**: Implement centralized `ADVERTISER_TIERS` configuration in `backend/app/models/marketing.py`.

## 2. Tier Engine (ENG)

- [ ] **ENG-01**: Implement `TierEngine` service to calculate current tier, next tier thresholds, and progress percentages.
- [ ] **ENG-02**: Integrate `TierEngine` into `OrderService.complete_order` to atomically update gold totals and trigger rank-ups.
- [ ] **ENG-03**: Create a one-time data initialization script to backfill historical gold totals and assign initial tiers for existing users.
- [ ] **ENG-04**: Implement `Tier Snapshotting` logic to record the advertiser's current rate on the `Order` record at confirmation.

## 3. API Schema (API)

- [ ] **API-01**: Update `AdvertiserEarningsResponse` schema to include `current_tier`, `current_rate`, `total_gold_generated`, `next_tier_threshold`, and `progress_percentage`.

## 4. Frontend: Advertiser Dashboard (UI)

- [ ] **UI-01**: Update `AdvertiserStatsBar` to display dynamic tier labels, current commission percentage, and a visual progress bar.
- [ ] **UI-02**: Implement "Next Tier" hint (e.g., "Sell 5.2M gold more for Gold tier").
- [ ] **UI-03**: Update `MyOrdersPage` to display "Your Cut" based on the `commission_rate_snapshot` for each order.
- [ ] **UI-04**: Implement rank-up toast notifications using `useToast` hook when a tier promotion is detected.

## 5. Admin Management (ADM)

- [ ] **ADM-01**: Add a tier override dropdown to the `UsersTab` in the Admin Dashboard.
- [ ] **ADM-02**: Implement a basic Tier Audit Log view or integration in the existing Audit Log to track manual overrides.

## Future Requirements

- **CORE-04**: Multi-game tier weighting (different thresholds per game).
- **UI-05**: Animated "Tier Up" celebration modal.
- **ENG-05**: Automated Discord role syncing based on advertiser tier.

## Out of Scope

- **Retroactive Gold for Cancelled Orders**: Only completed/paid orders contribute to lifetime gold.
- **Tier Downgrades**: This milestone only supports permanent upgrades or manual admin resets.
- **Variable Tier Rates per Service**: Tier rates are global per advertiser.

## Traceability

| REQ-ID | Phase | Status |
|--------|-------|--------|
| CORE-01| Phase 15 | Pending |
| CORE-02| Phase 15 | Pending |
| CORE-03| Phase 15 | Pending |
| ENG-01 | Phase 15 | Pending |
| ENG-02 | Phase 16 | Pending |
| ENG-03 | Phase 18 | Pending |
| ENG-04 | Phase 15 | Pending |
| API-01 | Phase 16 | Pending |
| UI-01  | Phase 17 | Pending |
| UI-02  | Phase 17 | Pending |
| UI-03  | Phase 17 | Pending |
| UI-04  | Phase 17 | Pending |
| ADM-01 | Phase 18 | Pending |
| ADM-02 | Phase 18 | Pending |
