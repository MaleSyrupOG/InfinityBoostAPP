# Roadmap: v2.1 Advertiser Tier System

## Phases

- [ ] **Phase 15: Database Schema & Tier Engine** - Foundation for tiered commissions and historical rate tracking.
- [ ] **Phase 16: Rank-up Logic & API Schema** - Automation of tier upgrades and exposure of tier data via API.
- [ ] **Phase 17: Advertiser Dashboard & UI Feedback** - Visual representation of progress and earnings for advertisers.
- [ ] **Phase 18: Admin Overrides & Data Migration** - Management tools and backfilling historical data for existing users.

## Phase Details

### Phase 15: Database Schema & Tier Engine
**Goal**: Establish the data foundation and core calculation logic for the tiered system.
**Depends on**: Nothing
**Requirements**: CORE-01, CORE-02, CORE-03, ENG-01, ENG-04
**Success Criteria**:
  1. User records contain `advertiser_tier` and `total_gold_advertised` fields.
  2. Order records contain `commission_rate_snapshot` field.
  3. `TierEngine` correctly calculates tiers and progress based on central configuration.
  4. New orders automatically capture the advertiser's current commission rate upon confirmation.
**Plans**: TBD

### Phase 16: Rank-up Logic & API Schema
**Goal**: Automate the progression system and prepare data for frontend consumption.
**Depends on**: Phase 15
**Requirements**: ENG-02, API-01
**Success Criteria**:
  1. Advertiser's lifetime gold total increases automatically when an order is completed.
  2. Advertiser's tier is automatically upgraded when gold thresholds are crossed.
  3. API returns comprehensive tier statistics (current tier, next tier, progress percentage).
**Plans**: TBD

### Phase 17: Advertiser Dashboard & UI Feedback
**Goal**: Provide advertisers with clear visibility into their status and progress.
**Depends on**: Phase 16
**Requirements**: UI-01, UI-02, UI-03, UI-04
**Success Criteria**:
  1. Advertiser stats bar shows current tier, commission rate, and a visual progress bar.
  2. "Next Tier" hint clearly displays how much more gold is needed for the next rank.
  3. My Orders page displays "Your Cut" based on the commission rate at the time of the order.
  4. A celebratory toast notification appears when an advertiser ranks up.
**Plans**: TBD

### Phase 18: Admin Overrides & Data Migration
**Goal**: Enable administrative control and ensure existing users are correctly integrated.
**Depends on**: Phase 17
**Requirements**: ADM-01, ADM-02, ENG-03
**Success Criteria**:
  1. Admins can manually override a user's tier via a dropdown in the User management tab.
  2. Manual tier overrides are logged in the system audit trail.
  3. Existing advertisers have their tiers and gold totals correctly initialized based on historical order data.
**Plans**: TBD

## Progress

| Phase | Plans Complete | Status | Completed |
|-------|----------------|--------|-----------|
| 15. Database Schema & Tier Engine | 0/0 | Not started | - |
| 16. Rank-up Logic & API Schema | 0/0 | Not started | - |
| 17. Advertiser Dashboard & UI Feedback | 0/0 | Not started | - |
| 18. Admin Overrides & Data Migration | 0/0 | Not started | - |
