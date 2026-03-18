# Epic 13 Retrospective: Reputation & Trust System

**Date:** 2026-03-19
**Facilitator:** Claude Opus 4.6
**Participant:** Krase

## Epic Summary

**Epic:** 13 — Reputation & Trust System
**Stories:** 2/2 completed (13.1 + 13.2)
**Commits:** 2 feature commits + review fixes included in each
**Status:** COMPLETE

### Stories Delivered

| Story | Title | Key Deliverable |
|-------|-------|-----------------|
| 13.1 | Public Trust Indicators & Badges | 8 badge types (Verified/Bronze/Silver/Gold/Elite + 3 specialty), trust score (0-100), badge_service.py, BoosterBadge component, badges on profile + homepage |
| 13.2 | Community Reputation Scores | Account age as 5th factor, per-factor breakdown API (typed Pydantic model), TrustScoreBreakdown hover/click popover, "New Booster" label |

### Data Fix Applied

- **Backfilled `total_completed` counter** — 2 boosters had 0 despite completed OrderBooster records. Root cause: orders were completed before the counter increment logic was deployed (v1 Phase 10). One-time SQL `UPDATE` from `order_boosters` count. Going forward the counter increments automatically on order completion.

## What Went Well

1. **No migration needed.** Badges and trust scores are computed on-the-fly from existing data (`total_completed`, `OrderBooster`, `Service.category`, `User.created_at`). Zero new tables, zero schema changes. Data is always fresh and never stale.

2. **Clean separation of concerns.** `badge_service.py` contains only pure functions (`compute_badges`, `compute_trust_score`) and lightweight SQL helpers (`get_category_counts`, `get_booster_ob_stats`). No side effects, easily testable.

3. **Code review caught important issues:**
   - 13.1: All completion tiers awarded instead of just highest (H3), Order.status not verified in category counts (H2), inflated list-view trust scores from null defaults (M1)
   - 13.2: Untyped `dict` on Pydantic response model (H1), naive datetime pattern (M4)

4. **Progressive disclosure in API.** List endpoint returns badges (top 3) but no trust score (avoids inflated scores from missing stats). Detail endpoint returns full badges + trust score + breakdown. No unnecessary DB queries on the list view.

5. **Frontend component reuse.** `BoosterBadge` component used on both profile page and homepage cards. Lucide icons already in project — no new dependencies.

## What Could Be Improved

1. **`total_completed` counter drift.** The denormalized counter can get out of sync if orders are completed through non-standard paths (direct DB edits, migration issues). Should add a periodic reconciliation job or at least a self-healing check on profile load.

2. **Trust score not on list view.** We intentionally omitted trust score from the booster list to avoid inflated scores, but this means customers can't compare trust scores without clicking into each profile. A batch computation endpoint (like booster-performance in Epic 12) could provide accurate list-view scores.

3. **Specialty badges require 50+ completions in a category.** With the current low order volume, no booster will earn these for a long time. The threshold might need tuning as the platform grows.

4. **No badge notifications.** When a booster earns a new badge (e.g., crosses 10 completions → Verified), there's no notification or celebration. A Sonner toast or Discord DM would add delight.

## Lessons Learned

1. **Denormalized counters need backfill scripts.** Any `total_X` counter field should have a corresponding backfill SQL ready for when data drifts. The `total_completed` was 0 for active boosters — invisible until the trust score feature exposed it.

2. **Production enum values are UPPERCASE.** The `order_boosters.status` enum stores `COMPLETED` not `completed`. The badge service query uses the Python enum (`OrderBoosterStatus.COMPLETED`) which maps correctly, but raw SQL queries need uppercase. This is a recurring lesson (see MEMORY.md).

3. **Typed Pydantic models > bare dict.** The initial `trust_breakdown: dict | None` was caught by review. Always define proper response models — it costs 5 lines but gives API consumers (and the frontend team) type safety.

4. **Hover + click for popover.** Desktop users expect hover, mobile users expect tap. Supporting both with `onMouseEnter`/`onMouseLeave` + `onClick` covers both cases cleanly.

## Action Items

| # | Action | Owner | Priority |
|---|--------|-------|----------|
| 1 | Add periodic `total_completed` reconciliation (background task or self-healing on profile load) | Krase | Medium |
| 2 | Consider badge-earned Discord DM notification when crossing thresholds | Krase | Low |
| 3 | Tune specialty badge thresholds based on actual order volume data | Krase | Low |

## Metrics

- **Stories completed:** 2/2 (100%)
- **Commits:** 2 feature commits
- **Code review findings fixed:** ~8 across both stories (3 HIGH + 5 MED)
- **New backend files:** 1 (`badge_service.py`)
- **New frontend components:** 2 (`BoosterBadge.tsx`, `TrustScoreBreakdown.tsx`)
- **Badge types:** 8 (5 completion + 3 specialty)
- **Trust score factors:** 5 (completions 25%, rating 25%, response 20%, acceptance 20%, age 10%)
- **DB migrations:** 0 (all computed from existing data)
