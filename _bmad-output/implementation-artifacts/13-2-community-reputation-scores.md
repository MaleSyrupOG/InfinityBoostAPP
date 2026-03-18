# Story 13.2: Community Reputation Scores

Status: done

## Story

As a system,
I want to display community reputation scores with transparent breakdowns,
so that the platform fosters trust through data-driven reputation.

## Context: What Already Exists (from Story 13.1)

**Backend (`badge_service.py`):**
- `compute_trust_score(completions, rating, response_time, acceptance_rate)` → int 0-100 or None (<5 completions)
- Weights: completions 30%, rating 30%, response time 20%, acceptance rate 20%
- Returns single number, no breakdown
- Does NOT include account age

**Frontend (BoosterProfile.tsx):**
- Trust score displayed as colored number (green >80, yellow >60, orange >40, red <40)
- No breakdown tooltip — just a raw number
- "New Booster" badge shown when `total_completed === 0`

**API (`GET /customer/boosters/{id}`):**
- Returns `trust_score: int | null` — single number
- Returns `badges` array — completion + specialty badges

**Gaps to fill (from AC):**
1. Account age not in trust score calculation
2. No per-factor breakdown in API response
3. No breakdown tooltip/popover on frontend
4. "New Booster" not explicitly tied to null trust score display

## Acceptance Criteria

1. **Given** booster has activity history **When** reputation score calculated **Then** composite of: completions (weighted), rating (weighted), response time (weighted), acceptance rate (weighted), account age (weighted) **And** algorithm is deterministic
2. **Given** customer views profile **When** reputation displayed **Then** shown as 0-100 numerical indicator **And** breakdown of contributing factors available on hover/tap
3. **Given** scores updated **When** new order completed or review submitted **Then** score recalculated on next refresh (already met — computed on-the-fly)
4. **Given** new booster **When** reputation queried **Then** "New Booster" shown, no misleading score

## Tasks / Subtasks

- [ ] Task 1: Enhance trust score with account age + breakdown (AC: #1)
  - [ ] 1.1 Add `account_age_days` parameter to `compute_trust_score()` — accounts older than 180 days get full credit
  - [ ] 1.2 Adjust weights: completions 25%, rating 25%, response time 20%, acceptance rate 20%, account age 10%
  - [ ] 1.3 Return breakdown dict alongside score: `{completion: X, rating: X, response: X, acceptance: X, age: X, total: X}`

- [ ] Task 2: Update API to return score breakdown (AC: #2)
  - [ ] 2.1 Add `trust_breakdown` dict to `BoosterProfileResponse` (detail view only)
  - [ ] 2.2 Pass `account_age_days` from `User.created_at` to trust score computation

- [ ] Task 3: Add breakdown tooltip on frontend (AC: #2, #4)
  - [ ] 3.1 Add `TrustBreakdown` type to frontend API types
  - [ ] 3.2 Create tooltip/popover showing per-factor scores when hovering/tapping trust score
  - [ ] 3.3 Show "New Booster" label when trust_score is null (already partially done — formalize)

## Dev Notes

### Trust Score Breakdown Response
```python
{
    "trust_score": 78,
    "trust_breakdown": {
        "completions": {"score": 85, "weight": 25, "label": "Completions"},
        "rating": {"score": 92, "weight": 25, "label": "Rating"},
        "response_time": {"score": 70, "weight": 20, "label": "Response Time"},
        "acceptance_rate": {"score": 65, "weight": 20, "label": "Acceptance Rate"},
        "account_age": {"score": 100, "weight": 10, "label": "Account Age"},
    }
}
```

### Account Age Scoring
- 0 days = 0, scales linearly to 100 at 180 days, capped at 100
- `min(account_age_days / 180.0, 1.0) * 100`

### Frontend Tooltip
Use a simple hover popover (no external lib needed — position absolute with z-index). Show 5 bars with labels and scores. Color-code each bar same as overall score colors.

### Key Files
- `backend/app/services/badge_service.py` — enhance `compute_trust_score()`
- `backend/app/routers/customer.py` — add breakdown to response
- `frontend/src/services/api/customer.ts` — add types
- `frontend/src/pages/BoosterProfile.tsx` — add breakdown tooltip
- `frontend/src/components/TrustScoreBreakdown.tsx` — NEW: breakdown popover

## Dev Agent Record

### Agent Model Used

### Debug Log References

### Completion Notes List

### File List
