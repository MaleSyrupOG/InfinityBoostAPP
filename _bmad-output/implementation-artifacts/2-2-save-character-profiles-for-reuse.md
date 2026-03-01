# Story 2.2: Save Character Profiles for Reuse

Status: done

## Story

As a customer,
I want to save my character profiles for reuse across future orders,
so that I don't have to re-enter character details every time I place an order.

## Acceptance Criteria

1. **Given** a customer submits an order with character details **When** the order is created successfully **Then** the character profile is saved to their account for future reuse (if not already saved with identical name+realm+region).

2. **Given** a customer starts a new order **When** the order form loads **Then** a dropdown/selector of saved character profiles is presented above the manual form fields **And** selecting a profile auto-fills character name, realm, faction, class, and region fields.

3. **Given** a customer has multiple saved characters **When** they view their saved profiles (Dashboard > Saved Characters) **Then** they can edit or delete any saved character profile **And** deleting a profile does not affect existing orders that used it.

4. **Given** a customer selects a saved profile and modifies a field in the order form **When** they submit the order **Then** the order uses the modified values **And** they are prompted whether to update the saved profile or keep the original.

## Tasks / Subtasks

- [x] Task 1: Backend — Add PATCH endpoint for saved characters (AC: #3)
  - [x] 1.1: Add `SavedCharacterUpdate` schema (partial update, all fields optional) in `backend/app/routers/customer.py` alongside existing schemas
  - [x] 1.2: Add `PATCH /customer/characters/{character_id}` endpoint with user ownership check
  - [x] 1.3: Handle `is_default=True` update (unset other defaults, same pattern as create)
  - [x] 1.4: Validate fields with same validators as `SavedCharacterCreate` (validate_wow_name, region/faction enum checks)

- [x] Task 2: Frontend — Character selector in OrderModal (AC: #2)
  - [x] 2.1: Fetch saved characters via `useQuery(['saved-characters'], customerApi.getCharacters)` at top of OrderModal
  - [x] 2.2: Render character selector dropdown above form fields (only when characters exist + user is authenticated)
  - [x] 2.3: On character selection, auto-fill `character_name`, `character_realm`, `character_class`, `faction` into formData — also set region via `setRegion` if parent passes setter
  - [x] 2.4: Track `selectedCharacterId` state to detect modifications for Task 4
  - [x] 2.5: Add "New Character" option in selector to clear fields back to empty

- [x] Task 3: Frontend — Auto-save character after order (AC: #1)
  - [x] 3.1: After successful order creation, compare submitted character data against existing saved characters
  - [x] 3.2: If no matching character (name+realm+region), call `customerApi.createCharacter()` silently — no toast on success, log on error
  - [x] 3.3: Invalidate `['saved-characters']` query cache after save
  - [x] 3.4: Respect 10-character limit — skip auto-save if user already has 10 saved characters

- [x] Task 4: Frontend — Update prompt on modified profile (AC: #4)
  - [x] 4.1: On order success, if `selectedCharacterId` is set AND form fields differ from selected character's original values, show prompt
  - [x] 4.2: Prompt UI: small modal/dialog with "Update saved character?" — Yes/No buttons
  - [x] 4.3: "Yes" calls new `customerApi.updateCharacter(id, changedFields)` PATCH endpoint
  - [x] 4.4: "No" dismisses prompt, order confirmation shown as normal
  - [x] 4.5: Add `updateCharacter` method to `customerApi` in `frontend/src/services/api/customer.ts`
  - [x] 4.6: Add `UpdateCharacterData` interface to customer.ts and re-export from barrel

- [x] Task 5: Frontend — Edit characters in SavedCharacters.tsx (AC: #3)
  - [x] 5.1: Add inline edit mode to character cards (edit button toggles card to editable form)
  - [x] 5.2: On save, call `customerApi.updateCharacter(id, data)` via useMutation
  - [x] 5.3: On success, invalidate `['saved-characters']` query cache
  - [x] 5.4: Add validation consistent with create form (name/realm required, 2-50 chars)

- [x] Task 6: Backend tests (AC: #1, #2, #3, #4)
  - [x] 6.1: `test_update_saved_character` — PATCH with valid data returns 200
  - [x] 6.2: `test_update_saved_character_not_found` — 404 for non-existent ID
  - [x] 6.3: `test_update_saved_character_wrong_user` — 404 when another user's character
  - [x] 6.4: `test_update_saved_character_set_default` — unsets other defaults
  - [x] 6.5: `test_update_saved_character_invalid_name` — 422 validation error
  - [x] 6.6: `test_update_saved_character_partial` — only update one field, others unchanged

- [x] Task 7: Frontend E2E tests (AC: #2, #4)
  - [x] 7.1: `character selector renders saved characters when available`
  - [x] 7.2: `selecting a character auto-fills form fields`
  - [x] 7.3: `"New Character" clears form fields`
  - [x] 7.4: `edit mode in SavedCharacters component works`

## Dev Notes

### Architecture Patterns & Constraints

**Backend patterns to follow:**
- Router: `backend/app/routers/customer.py` — add PATCH endpoint alongside existing GET/POST/DELETE (lines 437-512)
- Schemas: `SavedCharacterCreate` and `SavedCharacterResponse` are defined inline in `customer.py` (lines 110-159), NOT in `backend/app/schemas/`. Add `SavedCharacterUpdate` in the same location
- Auth: `Depends(get_current_user)` returns `User` — all endpoints enforce ownership via `SavedCharacter.user_id == user.id`
- Model: `SavedCharacter` in `backend/app/models/customer.py` (lines 75-96) — NOT exported from `models/__init__.py`. Router imports directly from `app.models.customer`
- All datetimes: naive UTC via `_utc_now_naive()`
- No new Alembic migration needed — `saved_characters` table exists in `001_baseline.py`

**Frontend patterns to follow:**
- API module: `frontend/src/services/api/customer.ts` — add `updateCharacter` method + `UpdateCharacterData` interface
- Barrel export: update `frontend/src/services/api.ts` to re-export `UpdateCharacterData`
- Data fetching: TanStack Query v5 — `useQuery` for fetch, `useMutation` for create/update/delete
- Form state: `useState` with controlled inputs (project convention, no form library)
- Styling: TailwindCSS with WoW theme (`bg-wow-card`, `text-wow-gold`, `font-cinzel`)
- Character selector: simple `<select>` dropdown, styled with `input` class

**OrderModal integration details:**
- `OrderModal.tsx` (`frontend/src/components/OrderModal.tsx`) — the primary file to modify
- Props interface `OrderModalProps` includes `region: Region` passed from parent `ServiceDetail.tsx`
- Form state already has: `character_name`, `character_realm`, `character_class`, `faction`
- The `region` field is NOT in form state — it comes from parent props. Character selector must handle region separately
- On auto-fill, if saved character's region differs from current page region, show a note but allow it (region can be changed in parent `ServiceDetail.tsx` via `RegionSelector`)

**SavedCharacters.tsx integration details:**
- `frontend/src/components/SavedCharacters.tsx` — existing management component (198 lines)
- Currently has: create form (with inline form toggle), character cards with delete button
- Uses `useQuery(['saved-characters'])` and `useMutation` for create/delete
- Class field is a free-text `<input>` — should be changed to `<select>` dropdown matching OrderModal's `WOW_CLASSES` list for consistency
- Add edit button + inline edit mode to existing character cards

### Existing Code to Reuse (DO NOT Reinvent)

| What | Where | Usage |
|------|-------|-------|
| SavedCharacter model | `backend/app/models/customer.py:75-96` | SQLAlchemy model with id, user_id, name, realm, region, faction, character_class, is_default |
| SavedCharacterCreate schema | `backend/app/routers/customer.py:110-147` | Pydantic v2 with validators — copy pattern for Update schema |
| SavedCharacterResponse schema | `backend/app/routers/customer.py:149-158` | Response serialization — reuse as-is |
| GET /customer/characters | `backend/app/routers/customer.py:437-449` | Returns all user's characters, ordered by is_default DESC |
| POST /customer/characters | `backend/app/routers/customer.py:452-488` | Creates character, 10-per-user limit, default flag management |
| DELETE /customer/characters/{id} | `backend/app/routers/customer.py:491-512` | Ownership check + delete |
| customerApi (frontend) | `frontend/src/services/api/customer.ts:89-115` | getCharacters, createCharacter, deleteCharacter |
| SavedCharacter type (frontend) | `frontend/src/services/api/customer.ts:3-11` | TypeScript interface |
| CreateCharacterData type | `frontend/src/services/api/customer.ts:13-20` | TypeScript interface |
| SavedCharacters component | `frontend/src/components/SavedCharacters.tsx` | Dashboard management UI — enhance with edit |
| OrderModal component | `frontend/src/components/OrderModal.tsx` | Order form — enhance with character selector |
| validate_wow_name | `backend/app/validation.py:19-30` | WoW name validation (2-50 chars) |
| WOW_CLASSES constant | `frontend/src/components/OrderModal.tsx:25-28` | 13 WoW classes array — extract to shared if needed |
| useAuth | `frontend/src/context/AuthContext.tsx` | Check isAuthenticated before fetching characters |
| barrel exports | `frontend/src/services/api.ts:28-38` | Re-exports SavedCharacter, CreateCharacterData |

### Schema Inconsistency to Note

- `SavedCharacter.realm` is `String(50)` in model/migration
- `Order.character_realm` is `String(100)` in Order model
- This is harmless for Story 2.2 (auto-fill copies shorter realm), but note for awareness

### Character Matching Logic (Task 3 — Auto-Save)

When checking if a character already exists before auto-save, compare:
- `name.toLowerCase()` + `realm.toLowerCase()` + `region.toLowerCase()`
- This is a **frontend-only** check against the fetched `saved-characters` query data
- Do NOT add a backend duplicate-check endpoint — keep it simple client-side

### Update Prompt Logic (Task 4)

The update prompt flow:
1. User selects saved character (store `selectedCharacterId` + snapshot of original values)
2. User modifies fields and submits order
3. Order succeeds → compare current form values vs original character snapshot
4. If any field differs → show "Update saved character?" prompt
5. User clicks "Yes" → PATCH endpoint called → cache invalidated
6. User clicks "No" → dismiss, show confirmation as normal

Fields to compare: `character_name`, `character_realm`, `faction`, `character_class`. Do NOT compare `region` (region comes from parent, not character profile).

### PATCH Endpoint Pattern

```python
@router.patch("/characters/{character_id}", response_model=SavedCharacterResponse)
async def update_saved_character(
    character_id: UUID,
    data: SavedCharacterUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
```

`SavedCharacterUpdate` should mirror `SavedCharacterCreate` but with ALL fields optional:
```python
class SavedCharacterUpdate(BaseModel):
    model_config = ConfigDict(strict=True)
    name: str | None = None
    realm: str | None = None
    region: str | None = None
    faction: str | None = None
    character_class: str | None = None
    is_default: bool | None = None
```
Apply same validators but only when value is not None. Use `model_dump(exclude_unset=True)` to get only provided fields.

### Accessibility Requirements (WCAG 2.1 AA)

- Character selector: `<select>` with `<label htmlFor>`, `aria-label="Select saved character"`
- Update prompt dialog: `role="dialog"`, `aria-modal="true"`, focus trapped inside
- Edit mode in SavedCharacters: focus management when toggling between view/edit
- All buttons: min 44px touch targets, descriptive aria-labels

### Project Structure Notes

- No new files needed — only modifications to existing files
- No new Alembic migration needed — table already exists
- Frontend barrel export `api.ts` needs `UpdateCharacterData` added to re-exports

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Epic-2, Story 2.2]
- [Source: backend/app/models/customer.py:75-96 — SavedCharacter model]
- [Source: backend/app/routers/customer.py:110-159 — SavedCharacterCreate/Response schemas]
- [Source: backend/app/routers/customer.py:437-512 — GET/POST/DELETE character endpoints]
- [Source: frontend/src/services/api/customer.ts — SavedCharacter types + API methods]
- [Source: frontend/src/components/SavedCharacters.tsx — Dashboard character management]
- [Source: frontend/src/components/OrderModal.tsx — Order form to integrate character selector]
- [Source: frontend/src/services/api.ts:28-38 — Barrel re-exports for customer types]
- [Source: backend/app/validation.py:19-30 — validate_wow_name validator]

### Previous Story Intelligence (Story 2.1 Learnings)

**Patterns established in Story 2.1 that MUST be maintained:**
- OrderModal uses `useState` for form state, `useEffect([isOpen])` for reset on close
- Form validation is synchronous, inline errors with `aria-describedby`
- Focus management via `document.getElementById()` mapping
- `useMutation` with `onSuccess` (query invalidation) and `onError` (inline error display)
- API errors shown inline (not toast — `ToastProvider` only wraps AdminLayout)
- Faction is radio buttons, class is `<select>` dropdown from `WOW_CLASSES`
- Region comes from parent `ServiceDetail.tsx` props, not form state

**Anti-patterns from Story 2.1 code review to AVOID:**
- Using `useRef` for focus management — use DOM query via `document.getElementById()`
- Missing ARIA attributes on interactive elements (always add `aria-required`, `aria-invalid`, `aria-describedby`)
- Stale modal state — always reset ALL state when `isOpen` changes to false
- Silent error swallowing — always log or display errors

**Debug insights from Story 2.1:**
- Playwright mock pattern `**/services/**` intercepted Vite module requests — use `isApiRequest()` guard
- Button selectors can match unintended elements — use anchored regex patterns
- `.env` has `VITE_API_URL` for production domain — E2E mocks must match external domain

### Git Intelligence

**Recent commits:**
- `906654a` feat: implement story 2.1 — create order with character details with code review fixes
- `df2d897` feat: implement story 1.9 — progressive web app installation

**Commit convention:** `feat: implement story X.Y — short description with code review fixes`

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

No debug issues encountered during implementation.

### Completion Notes List

- Task 1: Added `SavedCharacterUpdate` Pydantic schema with all-optional fields and same validators as Create. Added PATCH endpoint with ownership check, is_default toggle, and `model_dump(exclude_unset=True)` for partial updates. Follows `flush() -> refresh() -> commit()` pattern per project conventions.
- Task 2: Added saved character selector dropdown to OrderModal, fetches via `useQuery(['saved-characters'])` when authenticated. Auto-fills character_name, character_realm, character_class, faction on selection. Shows region mismatch note when character region differs from current page region. "New Character" option clears all fields.
- Task 3: After successful order creation, compares submitted character data against saved characters (name+realm+region case-insensitive match). Auto-saves new characters silently via `customerApi.createCharacter()`, respects 10-character limit, invalidates query cache on success. Skips auto-save when a saved character was selected.
- Task 4: Detects modifications to selected character by comparing form values against snapshot. Shows "Update saved character?" prompt in confirmation state with Yes/No buttons. "Yes" calls PATCH endpoint with only changed fields. Added `UpdateCharacterData` interface and `updateCharacter` method to customer API module and barrel export.
- Task 5: Added inline edit mode to SavedCharacters character cards with Edit/Cancel buttons. Uses `useMutation` for PATCH calls with only changed fields (partial update). Added validation matching create form (name/realm: 2-50 chars required). Changed class field from free-text input to `<select>` dropdown matching `WOW_CLASSES` for consistency. All interactive elements have proper ARIA labels and 44px touch targets.
- Task 6: Created `test_saved_characters.py` with 6 backend tests covering: valid update, not found, wrong user ownership, default flag management, invalid name validation, and partial update.
- Task 7: Created `character-profiles.spec.ts` with 4 Playwright E2E tests covering: character selector rendering, auto-fill on selection, "New Character" clearing fields, and edit mode in SavedCharacters. All 4 tests pass. Existing order-creation tests (5) pass with no regressions. Full suite: 101 passed (10 pre-existing failures unrelated to this story).

### Change Log

- 2026-03-01: Implemented Story 2.2 — Save Character Profiles for Reuse. Added PATCH endpoint for saved characters, character selector in OrderModal with auto-fill, auto-save after order creation, update prompt on modified profile, inline edit mode in SavedCharacters dashboard, 6 backend tests, 4 frontend E2E tests.
- 2026-03-01: Code review fixes (7 issues resolved): Added min-length validation to `validate_wow_name` (fixes test_update_saved_character_invalid_name), added focus trap and alertdialog role to update prompt (WCAG fix), fixed character_class clearing to send null instead of empty string/undefined, extracted WOW_CLASSES to shared constant, added updateMutation error handling in SavedCharacters, fixed handleCharacterSelect to preserve service option errors, added model_validator to reject explicit null for name/realm.

### File List

- `backend/app/routers/customer.py` — Modified: Added `SavedCharacterUpdate` schema and `PATCH /customer/characters/{character_id}` endpoint; code review: added min-length validation, model_validator for null rejection, empty-string-to-null normalization for character_class
- `frontend/src/components/OrderModal.tsx` — Modified: Added character selector dropdown, auto-save logic, update prompt, selectedCharacterId tracking; code review: focus trap on update prompt, alertdialog role, imported shared WOW_CLASSES, fixed changedFields type and character_class null handling, selective error clearing
- `frontend/src/components/SavedCharacters.tsx` — Modified: Added inline edit mode, update mutation, class field changed to select dropdown, edit validation; code review: added updateMutation onError with error display, fixed character_class clearing to send null, imported shared WOW_CLASSES
- `frontend/src/services/api/customer.ts` — Modified: Added `UpdateCharacterData` interface and `updateCharacter` method; code review: character_class accepts string | null
- `frontend/src/services/api.ts` — Modified: Added `UpdateCharacterData` to barrel re-exports
- `frontend/src/utils/wow-constants.ts` — New: Shared WOW_CLASSES constant (extracted from OrderModal and SavedCharacters)
- `backend/tests/test_saved_characters.py` — New: 6 backend tests for PATCH endpoint
- `frontend/tests/character-profiles.spec.ts` — New: 4 Playwright E2E tests for character selector and edit mode
