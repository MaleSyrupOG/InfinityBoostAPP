# Story 14.1: Multi-Game Platform Infrastructure

Status: done

## Story

As a platform operator,
I want the infrastructure to support multiple game titles beyond WoW,
so that the platform can expand to new markets without architectural redesign.

## Context: What Already Exists

**Backend:**
- `Game` model: id, name, slug, subtitle, description, image_url, is_active, sort_order
- `Service.game_id` FK — services are assigned to games
- `Bundle.game_id` FK — bundles are assigned to games
- Full CRUD endpoints: `GET/POST/PUT/DELETE /games`, image upload
- `GET /services?game_id=X` filters services by game
- `GET /marketing/bundles?game_id=X` filters bundles by game

**Frontend:**
- Game selector grid on `/services` page — users pick a game, then see its services
- Admin GamesTab with full CRUD + image upload
- Games cached 1 hour via Redis

**What's missing (from ACs):**
1. `Order` has no `game_id` — can only determine game by joining through `Service` (nullable FK)
2. Categories are a global `ServiceCategory` enum — not configurable per game
3. No per-game currency type or region configuration on Game model
4. No global game context (game selection only on /services, not site-wide)
5. Booster specialties/reviews not scoped per game
6. No cross-game data leakage prevention at query level

## Acceptance Criteria

1. **Given** platform supports WoW **When** new game added **Then** registered with: name, icon, categories, currency type, region config **And** no code deploy needed
2. **Given** multiple games supported **When** user visits **Then** game selector allows switching context **And** all UI scopes to selected game
3. **Given** multiple games share backend **When** data queried **Then** game_id is a dimension on orders, services, reviews **And** cross-game leakage prevented
4. **Given** new game added **When** infrastructure initializes **Then** auth, payment, admin work without modification **And** only game-specific config needed

## Tasks / Subtasks

- [ ] Task 1: Enhance Game model with per-game config (AC: #1, #4)
  - [ ] 1.1 Add `categories` JSONB column to Game — array of category strings configurable per game (replaces hardcoded ServiceCategory enum for new games, WoW keeps existing categories)
  - [ ] 1.2 Add `currency_name` column (String, default "Gold") — display name for the game's currency
  - [ ] 1.3 Add `regions` JSONB column — array of supported regions per game (default `["eu", "us"]`)
  - [ ] 1.4 Create Alembic migration for new columns
  - [ ] 1.5 Update GameCreate/GameUpdate schemas + admin CRUD endpoints

- [ ] Task 2: Add game_id to Order model (AC: #3)
  - [ ] 2.1 Add `game_id` FK to Order table (nullable, derived from Service at creation time)
  - [ ] 2.2 Create Alembic migration + backfill from `service.game_id`
  - [ ] 2.3 Set `order.game_id = service.game_id` in order creation logic
  - [ ] 2.4 Add game_id filter to order listing endpoints (customer, booster, admin)

- [ ] Task 3: Add global game context to frontend (AC: #2)
  - [ ] 3.1 Create `GameContext` provider — stores selected game_id in localStorage + URL param
  - [ ] 3.2 Add compact game selector to header/navbar (dropdown or pills — not full grid)
  - [ ] 3.3 Scope services, bundles, order history, and booster listing to selected game context
  - [ ] 3.4 Default to first active game (WoW) on initial visit

- [ ] Task 4: Scope queries by game_id (AC: #3)
  - [ ] 4.1 Add `game_id` filter to `GET /customer/boosters` — only show boosters who have completed orders in the selected game
  - [ ] 4.2 Add `game_id` filter to `GET /customer/orders` — customer order history
  - [ ] 4.3 Add `game_id` filter to analytics endpoints (orders, revenue, service popularity)

## Dev Notes

### Migration Strategy
Two migrations needed:
1. **Game columns**: Add `categories`, `currency_name`, `regions` to `games` table. Backfill WoW with `["MYTHIC_PLUS","RAID","PVP","LEVELING","GOLD","ACHIEVEMENT","GIFT_CARD"]`, `"Gold"`, `["eu","us"]`
2. **Order game_id**: Add `game_id` FK to `orders` table. Backfill from `JOIN services ON orders.service_id = services.id SET orders.game_id = services.game_id`

### Alembic Revision IDs
Keep <=32 chars per project convention. Use `043_game_config_cols` and `044_order_game_id`.

### Game Context Provider Pattern
```tsx
// GameContext stores { selectedGameId, games[] }
// Reads from localStorage on mount, writes on change
// Header shows compact game dropdown
// All API calls include game_id when set
```

### Categories: Enum vs JSONB
The existing `ServiceCategory` enum is used throughout the codebase. For WoW, keep using it. For new games, the `categories` JSONB on Game lets admins define custom category lists. The Service model's `category` column stays as an enum for WoW but new games could use a string-based approach in a future story. This story adds the config column — full dynamic categories is Story 14.2.

### Key Files
- `backend/app/models/game.py` — add columns
- `backend/app/models/order.py` — add game_id FK
- `backend/alembic/versions/043_game_config_cols.py` — NEW migration
- `backend/alembic/versions/044_order_game_id.py` — NEW migration
- `backend/app/routers/games.py` — update schemas
- `backend/app/routers/orders.py` — set game_id on creation, add filter
- `frontend/src/context/GameContext.tsx` — NEW: game context provider
- `frontend/src/components/Layout.tsx` — add game selector to header
- `frontend/src/pages/Services.tsx` — use game context instead of local state

### Existing Patterns
- `_utc_now_naive()` for datetimes in migrations
- `op.execute()` for backfill SQL in migrations
- `useRegion()` hook pattern — similar approach for `useGame()` context
- Redis cache invalidation on game update (already in games.py)

## Dev Agent Record

### Agent Model Used

### Debug Log References

### Completion Notes List

### File List
