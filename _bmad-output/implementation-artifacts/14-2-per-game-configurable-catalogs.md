# Story 14.2: Per-Game Configurable Catalogs and Flows

Status: done

## Story

As an admin,
I want service catalogs, booster profiles, and order flows to be configurable per game,
so that each game's unique requirements are accommodated.

## Context: What Already Exists

**Backend:**
- `GET /services?game_id=X` — services filter by game ✓
- `GET /marketing/bundles?game_id=X` — bundles filter by game ✓
- `Order.game_id` FK — orders tagged to game ✓ (14.1)
- `Game.categories` JSONB — per-game category list stored ✓ (14.1)
- `Game.currency_name` — per-game currency display name ✓ (14.1)
- `Game.regions` — per-game region list ✓ (14.1)

**Frontend:**
- Services page game selector grid ✓
- GameContext provider ✓ (14.1)
- Header game selector (hidden with <2 games) ✓ (14.1)

**Gaps to fill (from ACs):**
1. Customer order history (`GET /orders/my`) not filtered by game — no `game_id` query param
2. Booster listing (`GET /customer/boosters`) not filtered by game
3. Currency display hardcoded as "Gold" everywhere in frontend — not reading `game.currency_name`
4. Admin service creation doesn't offer game-specific categories from `game.categories` JSONB
5. No per-game booster specialties (boosters share one profile across all games)

## Acceptance Criteria

1. **Given** admin manages catalog for a specific game **When** they create services **Then** categories, pricing currency, and descriptions are game-specific
2. **Given** booster operates across multiple games **When** they configure profile **Then** specialties and availability are shared (per-game profiles deferred to future story)
3. **Given** different games share backend **When** order flow runs **Then** core infrastructure (payments, assignments, tracking) is shared, game_id is a dimension
4. **Given** customer browses platform **When** they select a game **Then** only services, boosters, and reviews for that game displayed **And** order history shows game filter

## Tasks / Subtasks

- [ ] Task 1: Add game_id filter to customer order history (AC: #4)
  - [ ] 1.1 Add optional `game_id` query param to `GET /orders/my` endpoint
  - [ ] 1.2 Filter orders by `Order.game_id` when provided

- [ ] Task 2: Add game_id filter to booster listing (AC: #4)
  - [ ] 2.1 Add optional `game_id` query param to `GET /customer/boosters`
  - [ ] 2.2 Filter to boosters who have completed orders in the selected game (via OrderBooster + Order.game_id)

- [ ] Task 3: Use game currency_name in frontend (AC: #1)
  - [ ] 3.1 Add `currency_name` to GameContext so any component can read it
  - [ ] 3.2 Replace hardcoded "g" suffix in key price displays (ServiceDetail, BundleDetail, order modal) with `game.currency_name` initial or abbreviation
  - [ ] 3.3 Keep "g" as default fallback when no game selected

- [ ] Task 4: Admin service creation uses game categories (AC: #1)
  - [ ] 4.1 In admin ServicesTab, when creating/editing a service with a game_id, fetch that game's `categories` array and use it as the category dropdown options
  - [ ] 4.2 Fallback to global `ServiceCategory` enum when game has no custom categories

- [ ] Task 5: Frontend pass game_id to API calls (AC: #4)
  - [ ] 5.1 Services page: use GameContext's selectedGameId (already uses URL param — connect to context)
  - [ ] 5.2 Customer dashboard: pass game_id from GameContext to order history API
  - [ ] 5.3 Homepage booster listing: pass game_id from GameContext to boosters API

## Dev Notes

### Customer Orders Filter
```python
@router.get("/my")
async def get_my_orders(
    game_id: UUID | None = None,  # NEW
    ...
):
    if game_id:
        query = query.where(Order.game_id == game_id)
```

### Booster Game Filter
Query boosters who have completed orders for the selected game:
```sql
SELECT DISTINCT ob.booster_id
FROM order_boosters ob
JOIN orders o ON ob.order_id = o.id
WHERE o.game_id = :game_id AND ob.status = 'COMPLETED'
```
Then filter the boosters list to only include those IDs.

### Currency Display
GameContext already provides `selectedGame` which has `currency_name`. In price displays:
- Current: `{formatGold(price)}g`
- Updated: `{formatGold(price)}${currencySymbol}` where `currencySymbol = selectedGame?.currency_name?.charAt(0).toLowerCase() || 'g'`

### Key Files
- `backend/app/routers/orders.py` — add game_id filter to /my
- `backend/app/routers/customer.py` — add game_id filter to /boosters
- `frontend/src/pages/ServiceDetail.tsx` — use currency from game context
- `frontend/src/pages/BundleDetail.tsx` — use currency from game context
- `frontend/src/pages/Dashboard.tsx` — pass game_id to order query
- `frontend/src/components/BoosterProfiles.tsx` — pass game_id to boosters query
- `frontend/src/pages/admin/tabs/ServicesTab.tsx` — game-aware category dropdown

### Per-Game Booster Profiles (Deferred)
AC #2 mentions per-game specialties/availability. This requires a junction table (booster_game_profiles) which is a significant schema change. For this story, boosters share one profile across games — per-game profiles are deferred to a future story.

## Dev Agent Record

### Agent Model Used

### Debug Log References

### Completion Notes List

### File List
