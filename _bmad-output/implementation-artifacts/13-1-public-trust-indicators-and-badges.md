# Story 13.1: Public Trust Indicators and Badges

Status: done

## Story

As a booster,
I want to earn public trust indicators and verified completion badges,
so that customers can quickly assess my reliability and choose me with confidence.

## Context: What Already Exists

**Backend (User model):**
- `total_completed` (int) — denormalized order count
- `average_rating` (float|null) — cached from reviews
- `booster_specialties` (str|null) — comma-separated
- No badge/achievement fields or tables for boosters

**Customer milestone system (reusable pattern):**
- `CustomerMilestone` enum + `CUSTOMER_MILESTONES` dict with thresholds, rewards, icons
- `CustomerMilestoneConfig` table — dynamic DB config
- `CustomerMilestoneAchievement` table — per-user achievement tracking with `achieved_at` + unique constraint
- Can be adapted for booster badges

**Frontend (BoosterProfile.tsx):**
- Shows: avatar, username, availability, rating, bio, specialties, stats cards, reviews
- "New Booster" badge when `total_completed === 0`
- No badges section

**Homepage (BoosterProfiles.tsx):**
- Shows top 6 boosters with rating, specialties, availability
- No badge indicators

## Acceptance Criteria

1. **Given** booster reaches milestones (50, 100, 250, 500 completions) **When** milestone achieved **Then** corresponding badge awarded and displayed on profile, visually distinct
2. **Given** booster has badges **When** profile viewed by customer **Then** badges section shows all earned badges **And** hover/tap shows criteria and date earned
3. **Given** booster has verified track record **When** trust indicators calculated **Then** includes: "Verified Booster" (10+ completions), completion milestone badges, specialty badges (50+ in a category), trust score (0-100)
4. **Given** booster account is warned **When** trust re-evaluated **Then** badges retained but warning indicator shown, trust score adjusted

## Tasks / Subtasks

- [ ] Task 1: Create booster badge model + computation logic (AC: #1, #3)
  - [ ] 1.1 Define `BoosterBadge` enum: VERIFIED (10+ completions), BRONZE_BOOSTER (50), SILVER_BOOSTER (100), GOLD_BOOSTER (250), ELITE_BOOSTER (500), plus specialty badges (MYTHIC_EXPERT, RAID_EXPERT, PVP_EXPERT — 50+ completions in category)
  - [ ] 1.2 Add `compute_booster_badges(user, category_counts)` pure function — returns list of earned badges with metadata (name, icon, description, threshold)
  - [ ] 1.3 Add `compute_trust_score(user, category_counts)` — weighted composite: completions (30%), rating (30%), response time (20%), acceptance rate (20%), capped 0-100
  - [ ] 1.4 No new DB table needed — badges are computed on-the-fly from existing data (total_completed, specialties, OrderBooster stats)

- [ ] Task 2: Add badges to booster API responses (AC: #1, #2, #3)
  - [ ] 2.1 Enhance `GET /customer/boosters/{id}` response with `badges` array and `trust_score`
  - [ ] 2.2 Enhance `GET /customer/boosters` list response with `badges` (top 3 only for compact display) and `trust_score`
  - [ ] 2.3 Query per-category completion counts from OrderBooster + Service for specialty badges

- [ ] Task 3: Add badges UI to BoosterProfile page (AC: #2, #4)
  - [ ] 3.1 Add `BoosterBadge` component — icon + name + tooltip with criteria and date context
  - [ ] 3.2 Add badges section to BoosterProfile.tsx between stats and reviews
  - [ ] 3.3 Add trust score display (circular gauge or progress bar, 0-100)
  - [ ] 3.4 Handle "New Booster" state — no score displayed, current badge shown

- [ ] Task 4: Add badge indicators to homepage booster cards (AC: #1)
  - [ ] 4.1 Show top badge icon next to booster name in BoosterProfiles.tsx grid
  - [ ] 4.2 Show trust score as small indicator on card

## Dev Notes

### Badge Definitions (computed, not stored)
```python
BOOSTER_BADGES = {
    "VERIFIED": {"name": "Verified Booster", "icon": "shield-check", "threshold": 10, "description": "Completed 10+ orders"},
    "BRONZE": {"name": "Bronze Booster", "icon": "award", "threshold": 50, "description": "Completed 50+ orders"},
    "SILVER": {"name": "Silver Booster", "icon": "award", "threshold": 100, "description": "Completed 100+ orders"},
    "GOLD": {"name": "Gold Booster", "icon": "trophy", "threshold": 250, "description": "Completed 250+ orders"},
    "ELITE": {"name": "Elite Booster", "icon": "crown", "threshold": 500, "description": "Completed 500+ orders"},
    "MYTHIC_EXPERT": {"name": "Mythic+ Expert", "icon": "key", "threshold": 50, "category": "MYTHIC_PLUS"},
    "RAID_EXPERT": {"name": "Raid Expert", "icon": "swords", "threshold": 50, "category": "RAID"},
    "PVP_EXPERT": {"name": "PvP Expert", "icon": "target", "threshold": 50, "category": "PVP"},
}
```

### Trust Score Algorithm
```python
def compute_trust_score(completions, avg_rating, avg_response_min, acceptance_rate):
    # Each factor normalized 0-100, then weighted
    completion_score = min(completions / 100, 1.0) * 100  # Caps at 100 completions
    rating_score = (avg_rating / 5.0) * 100 if avg_rating else 0
    response_score = max(0, 100 - avg_response_min) if avg_response_min else 50  # Lower is better
    acceptance_score = (acceptance_rate * 100) if acceptance_rate else 50

    return round(
        completion_score * 0.30 +
        rating_score * 0.30 +
        response_score * 0.20 +
        acceptance_score * 0.20
    )
```

### No Migration Needed
Badges are computed from existing data (total_completed, OrderBooster, Service category). No new tables or columns required. This keeps badges always in sync and avoids stale data.

### Category Completion Counts
To compute specialty badges, query:
```sql
SELECT s.category, COUNT(DISTINCT ob.order_id) as completions
FROM order_boosters ob
JOIN orders o ON ob.order_id = o.id
JOIN services s ON o.service_id = s.id
WHERE ob.booster_id = :uid AND ob.status = 'completed'
GROUP BY s.category
```

### Key Files
- `backend/app/services/badge_service.py` — NEW: badge computation + trust score
- `backend/app/routers/customer.py` — enhance booster profile endpoints
- `frontend/src/components/BoosterBadge.tsx` — NEW: badge component with tooltip
- `frontend/src/pages/BoosterProfile.tsx` — add badges section + trust score
- `frontend/src/components/BoosterProfiles.tsx` — add top badge to homepage cards

### Frontend Badge Icons
Use Lucide icons (already in project): ShieldCheck (verified), Award (bronze/silver), Trophy (gold), Crown (elite), Key (mythic), Swords (raid), Target (pvp)

## Dev Agent Record

### Agent Model Used

### Debug Log References

### Completion Notes List

### File List
