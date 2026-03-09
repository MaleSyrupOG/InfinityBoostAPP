# Story 7.1: Submit Reviews with Star Ratings

Status: done

## Story

As a customer,
I want to submit reviews with star ratings after order completion,
so that I can share my experience and help other customers choose quality boosters.

## Critical Context: Feature Is ~90% Built

The review/rating system already exists in production. This story closes remaining gaps against the acceptance criteria. **Do NOT rebuild existing functionality.**

### What Already Exists (DO NOT TOUCH unless fixing a gap)

| Component | Location | Status |
|---|---|---|
| Review model | `backend/app/models/customer.py:11-48` | Complete — Review with rating, comment, detailed ratings, would_recommend, is_public |
| POST /customer/reviews | `backend/app/routers/customer.py:275-412` | Complete — creates review, validates 1-5, sanitizes, recalculates avg, sends bot webhook |
| GET /customer/reviews | `backend/app/routers/customer.py:441-493` | Complete — public reviews, limit param |
| GET /customer/boosters/{id}/reviews | `backend/app/routers/customer.py:808-920` | Complete — paginated, Redis cached (5min TTL), composite index |
| GET /customer/orders/{id}/has-review | `backend/app/routers/customer.py:415-438` | Complete — duplicate check |
| GET /admin/reviews | `backend/app/routers/admin.py:1008-1076` | Complete — all reviews + stats (avg, distribution, recommend %) |
| FeedbackSurvey.tsx | `frontend/src/components/FeedbackSurvey.tsx` | Complete — auto-popup modal, 5-star picker, detailed ratings, comment, public toggle |
| StarRating.tsx | `frontend/src/components/StarRating.tsx` | Complete — display components (StarRating, StarRatingNumeric) |
| Reviews.tsx | `frontend/src/components/Reviews.tsx` | Complete — public reviews on home page |
| ReviewMarquee.tsx | `frontend/src/components/ReviewMarquee.tsx` | Complete — animated marquee on home page |
| BoosterProfile.tsx | `frontend/src/pages/BoosterProfile.tsx` | Complete — paginated reviews on booster profile |
| ReviewsTab.tsx | Admin tab | Complete — stats cards, distribution chart, review list |
| Bot webhook /webhook/new-review | `bot/main.py:799-873` | Complete — DM to booster with stars, ratings, comment |
| customer.ts API client | `frontend/src/services/api/customer.ts` | Complete — createReview, checkHasReview, getBoosterReviews, getPublicReviews |
| Pydantic schemas | `backend/app/routers/customer.py:55-110` | Complete — ReviewCreate, ReviewResponse, PaginatedReviewsResponse |
| DB index | Migration 009 | Complete — composite index (booster_id, is_public, created_at DESC) |
| Tests | `backend/tests/test_booster_profile.py` | 6 tests for booster reviews endpoint |

### What Is Missing (THIS IS THE ACTUAL WORK)

| Gap | AC Reference | Priority |
|---|---|---|
| **Review editing** — No PUT/PATCH endpoint; customer cannot edit existing review | AC #3: "customer can edit their existing review instead" | Required |
| **"Verified Purchase" indicator** — All reviews are from completed orders but no visual badge | AC #2: "review is marked as 'verified'" | Required |
| **Edit flow in FeedbackSurvey** — No UI to view/edit existing review | AC #3 | Required |
| **Tests for edit endpoint** | DoD | Required |

## Acceptance Criteria

1. **Given** a customer has a completed order
   **When** they navigate to the order detail page
   **Then** a review form is presented with a 1-5 star rating selector and an optional text review field
   **Status:** ✅ Already implemented (FeedbackSurvey.tsx auto-popup)

2. **Given** a customer submits a review
   **When** the review is saved
   **Then** it is associated with the order, the booster, and the customer
   **And** the booster's average rating is recalculated to include the new review
   **And** the review is marked as "verified" since it comes from a completed order
   **Status:** ⚠️ Partially done — needs "Verified Purchase" badge on review display

3. **Given** a customer attempts to submit a second review for the same order
   **When** the duplicate is detected
   **Then** the system rejects it with a message that the order has already been reviewed
   **And** the customer can edit their existing review instead
   **Status:** ❌ Rejection works, editing does not exist

4. **Given** a customer submits a review with only a star rating (no text)
   **When** the review is saved
   **Then** the review is accepted as valid — text is optional
   **Status:** ✅ Already implemented

## Tasks / Subtasks

- [x] Task 1: Add review edit endpoint (AC: #3)
  - [x] 1.1 Add `PUT /customer/reviews/{review_id}` endpoint in `backend/app/routers/customer.py`
  - [x] 1.2 Validate: only the review's customer_id can edit (not booster, not other customer)
  - [x] 1.3 Allow updating: rating, comment, communication_rating, speed_rating, skill_rating, would_recommend, is_public
  - [x] 1.4 Recalculate `booster.average_rating` after edit (same pattern as create: `func.avg(Review.rating)`)
  - [x] 1.5 Invalidate Redis cache for booster reviews after edit (`booster:reviews:{id}:*`)
  - [x] 1.6 Add `updated_at` column to Review model if not present (nullable DateTime, set on edit)
  - [x] 1.7 Create Alembic migration for `updated_at` column (if needed)
- [x] Task 2: Add "Verified Purchase" badge (AC: #2)
  - [x] 2.1 Add `is_verified: True` to `ReviewResponse` schema (hardcoded — all reviews come from completed orders)
  - [x] 2.2 Add "Verified Purchase" badge with checkmark icon on review display in `BoosterProfile.tsx`
  - [x] 2.3 Add "Verified Purchase" badge on review cards in `Reviews.tsx` and `ReviewMarquee.tsx`
  - [x] 2.4 Add "Verified" column/indicator in admin `ReviewsTab.tsx`
- [x] Task 3: Add edit flow in frontend (AC: #3)
  - [x] 3.1 Add `updateReview` method to `customerApi` in `frontend/src/services/api/customer.ts`
  - [x] 3.2 Add `getMyReview(orderId)` endpoint or use existing `has-review` to fetch review data
  - [x] 3.3 Update `FeedbackSurvey.tsx`: when `hasReview === true`, show existing review with "Edit Review" button
  - [x] 3.4 Pre-fill form with existing review data when editing
  - [x] 3.5 Use `useMutation` for PUT call, invalidate same query keys as create
- [x] Task 4: Tests (AC: all)
  - [x] 4.1 Test edit review success (update rating, comment)
  - [x] 4.2 Test edit review — only review owner can edit (403 for other user)
  - [x] 4.3 Test edit review — recalculates booster average_rating
  - [x] 4.4 Test edit review — nonexistent review returns 404
  - [x] 4.5 Test edit review — validates rating 1-5 range
  - [x] 4.6 Test is_verified field appears in review responses

## Dev Notes

### Backend Implementation

**Edit endpoint pattern** — Follow the existing `POST /customer/reviews` pattern in `customer.py:275-412`:
- Use `get_current_user` dependency for auth
- Query review by ID, verify `review.customer_id == user.id` (403 if not)
- Use `ReviewUpdate` schema (same fields as `ReviewCreate` minus `order_id`, all optional)
- Sanitize comment with existing `sanitize_string()` function (customer.py:31-36)
- Recalculate `booster.average_rating` with `func.avg(Review.rating).where(Review.booster_id == booster.id)`
- Invalidate Redis cache: delete keys matching `booster:reviews:{booster_id}:*`
- Flush, don't commit (router owns the commit via `db.commit()` pattern in this codebase — note: customer.py currently commits in endpoint, follow same pattern)

**Schema for edit:**
```python
class ReviewUpdate(BaseModel):
    rating: int | None = None  # 1-5
    comment: str | None = None
    is_public: bool | None = None
    communication_rating: int | None = None
    speed_rating: int | None = None
    skill_rating: int | None = None
    would_recommend: bool | None = None
    # Same validators as ReviewCreate for rating ranges
```

**ReviewResponse extension:**
```python
class ReviewResponse(BaseModel):
    # ... existing fields ...
    is_verified: bool = True  # All reviews are from completed orders
    updated_at: datetime | None = None  # None if never edited
```

**Migration for updated_at:**
- Add nullable `updated_at` column to `reviews` table
- Keep revision ID <=32 chars (Alembic varchar(32) limit)
- Current head: `024_payout_audit` — chain from there
- Use naive UTC datetime (asyncpg strict datetime rule)

### Frontend Implementation

**FeedbackSurvey.tsx edit flow:**
- When `hasReview === true`: instead of returning null, show a compact review card with the existing review data and an "Edit Review" button
- Clicking "Edit" opens the same modal but pre-filled with existing data
- Need a new API call to GET the existing review data for pre-filling — add `GET /customer/orders/{order_id}/review` endpoint that returns the review if it exists (or extend `has-review` to return the review data)
- On submit, call PUT instead of POST

**"Verified Purchase" badge:**
- Small green checkmark + "Verified Purchase" text
- Use existing pattern: `<span className="text-xs text-green-400 flex items-center gap-1"><CheckIcon /> Verified Purchase</span>`
- Place below customer name / above comment in all review card displays

### Existing Patterns to Follow

- **Router auth:** `get_current_user` dependency (not `get_current_admin`)
- **HTML sanitization:** `sanitize_string(value, max_length)` in customer.py
- **Redis cache invalidation:** `await redis_client.delete(key)` pattern — see customer.py:346-350
- **Bot webhook:** No webhook needed for edits (only send on create)
- **Audit logging:** Not required for customer review edits (low-risk action)
- **Error format:** `HTTPException(status_code=403, detail="...")` for auth failures

### Project Structure Notes

- All review-related backend code lives in `backend/app/routers/customer.py` — add edit endpoint there
- Review model in `backend/app/models/customer.py` — add `updated_at` column there
- Frontend API client in `frontend/src/services/api/customer.ts` — add `updateReview` and `getOrderReview` methods
- Tests in `backend/tests/test_booster_profile.py` — add edit tests there or create `test_reviews.py`

### Anti-Patterns to Avoid

- **DO NOT** create a separate reviews router — keep in customer.py
- **DO NOT** create a new Review model — extend existing one
- **DO NOT** add `is_verified` as a database column — it's always true, compute it in the schema
- **DO NOT** send bot webhook on review edit — only on create
- **DO NOT** use `db.flush()` pattern here — customer.py endpoints use `db.commit()` directly (different from service functions which use flush)
- **DO NOT** add new frontend components for the badge — inline the badge in existing review card JSX

### References

- [Source: backend/app/models/customer.py#Review] — Review model with all fields
- [Source: backend/app/routers/customer.py#L275-412] — POST /customer/reviews (create pattern to follow)
- [Source: backend/app/routers/customer.py#L415-438] — GET /customer/orders/{id}/has-review
- [Source: backend/app/routers/customer.py#L808-920] — GET booster reviews (Redis cache pattern)
- [Source: frontend/src/components/FeedbackSurvey.tsx] — Full review form with auto-popup
- [Source: frontend/src/services/api/customer.ts] — API client methods
- [Source: bot/main.py#L799-873] — Bot webhook handler for new reviews
- [Source: backend/tests/test_booster_profile.py] — Existing review tests
- [Source: _bmad-output/planning-artifacts/epics.md#Story-7.1] — Original acceptance criteria

### Previous Epic Intelligence (Epic 6)

- **Alembic head:** migration 025 (tier_config). New migration chains from latest head.
- **Alembic revision ID limit:** <=32 chars in varchar(32) column
- **asyncpg datetime:** All datetimes must be naive UTC — `datetime.now(timezone.utc).replace(tzinfo=None)`
- **Test DB:** SSH tunnel to remote PostgreSQL, NullPool isolation
- **Code review pattern:** Run code review after implementation to catch issues

## Dev Agent Record

### Agent Model Used
Claude Opus 4.6

### Debug Log References
- Initial Order fixture used `price` field which was renamed to `total_gold` — fixed to match current model

### Completion Notes List
- Task 1: Added `PUT /customer/reviews/{review_id}` endpoint with owner-only auth (403), `ReviewUpdate` schema with rating validators, avg rating recalculation via `func.avg()`, Redis cache invalidation, `updated_at` column + Alembic migration 026
- Task 1 bonus: Added `GET /customer/orders/{order_id}/review` endpoint to fetch existing review data for edit pre-fill
- Task 2: Added `is_verified: bool = True` to `ReviewResponse` (hardcoded, not a DB column). Added green checkmark "Verified Purchase" badge to BoosterProfile ReviewCard, Reviews.tsx, ReviewMarquee.tsx, and admin ReviewsTab.tsx
- Task 3: Added `updateReview` and `getOrderReview` to customerApi. Rewrote FeedbackSurvey.tsx: when `hasReview === true`, shows compact review card with Edit Review button. Edit modal pre-fills form data, uses `useMutation` for PUT call, invalidates relevant query keys
- Task 4: 10 tests in `test_reviews.py` — all passing: edit success, owner-only 403, avg rating recalc, 404, rating validation (422), GET order review success/404/403, is_verified in public + booster review responses

### Change Log
- 2026-03-09: Story 7.1 implementation complete — review editing, verified badge, edit UI flow, 10 tests
- 2026-03-09: Code review fixes — 7 issues fixed (2 HIGH, 3 MEDIUM, 2 LOW)

### Senior Developer Review (AI)

**Reviewer:** MaleSyrup on 2026-03-09
**Outcome:** Approved with fixes applied

**Issues Found & Fixed:**
- **H1** FeedbackSurvey.tsx: `submitted` state not reset on subsequent edits — added `setSubmitted(false)` in `startEditing()`
- **H2** PUT endpoint accepted `rating: null` causing DB IntegrityError — added non-nullable field guard in `update_review`; 2 new tests added
- **M1** `create_review` missing `flush()` before avg calculation — added explicit `await db.flush()` (consistent with `update_review`)
- **M2** N+1 queries in `get_public_reviews` — refactored to batch-load with `User.id.in_()` (same pattern as `get_booster_reviews`)
- **M3** `create_review` triple-fetched booster — reuse first fetch, save fields before commit
- **L1** ReviewMarquee fallback reviews `isVerified: false` — intentional (fake reviews), no change needed
- **L2** Admin ReviewsTab missing `updated_at` — added to backend response, frontend type, list badges, and detail panel

### File List
- backend/app/models/customer.py (modified — added `updated_at` column to Review)
- backend/app/routers/customer.py (modified — added ReviewUpdate schema, PUT endpoint, GET order review endpoint, is_verified+updated_at in ReviewResponse, batch-load in get_public_reviews, null guard in update_review, flush in create_review, eliminated triple booster fetch)
- backend/app/routers/admin.py (modified — added `updated_at` to review list response)
- backend/alembic/versions/026_review_updated_at.py (new — migration for updated_at column)
- backend/tests/test_reviews.py (new — 12 tests for edit endpoint, GET order review, is_verified, null rejection)
- frontend/src/services/api/customer.ts (modified — added UpdateReviewData interface, updateReview + getOrderReview methods, updated Review interface)
- frontend/src/services/api/admin.ts (modified — added `updated_at` to AdminReview interface)
- frontend/src/services/api.ts (modified — added UpdateReviewData export)
- frontend/src/components/FeedbackSurvey.tsx (modified — added edit flow with pre-fill, existing review card display, fixed submitted state reset)
- frontend/src/pages/BoosterProfile.tsx (modified — added Verified Purchase badge to ReviewCard)
- frontend/src/components/Reviews.tsx (modified — added Verified Purchase badge)
- frontend/src/components/ReviewMarquee.tsx (modified — added Verified badge, updated MarqueeReview interface)
- frontend/src/pages/admin/tabs/ReviewsTab.tsx (modified — added Verified indicator badge, Edited badge, updated_at in detail panel)
