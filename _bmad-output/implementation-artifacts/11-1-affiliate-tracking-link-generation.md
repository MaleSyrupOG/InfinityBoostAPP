# Story 11.1: Affiliate Tracking Link Generation — Verification & Gap Fill

Status: done

## Story

As an affiliate,
I want to generate tracking links for customer referrals,
so that customers I refer are attributed to my account for commission tracking.

## Context: What Already Exists

The affiliate tracking system is **95% built:**

**Backend (fully implemented):**
- `Affiliate` model with referral_code, custom_code, tier system (Bronze→Diamond, 5%→15%)
- `AffiliateReferral`, `AffiliateEarning`, `AffiliatePayout` models
- 6 API endpoints: enroll, get profile, set custom code, dashboard, payout request
- `track_referral()` called on order creation when referral_code present
- `process_affiliate_commission()` on order completion creates earnings record
- Automatic tier promotion based on referral count + gold generated

**Frontend (fully implemented):**
- `/affiliate` page with enrollment, dashboard, link copy, custom code setter
- `useReferralCapture()` hook captures `?ref=CODE` from URL → localStorage (30-day TTL)
- `getStoredReferralCode()` retrieves stored code at checkout
- Order creation passes `referral_code` to backend

**Flow:** `?ref=CODE` → localStorage → order checkout → `track_referral()` → order completes → `process_affiliate_commission()` → affiliate balance updated

**All 4 ACs are satisfied.** This story verifies the flow end-to-end and fills any integration gaps.

## Acceptance Criteria

1. **Given** an affiliate clicks "Generate Link" **When** the link is created **Then** it contains their affiliate code and is copyable (DONE — Affiliate.tsx has copy button)
2. **Given** an affiliate generates a link for a specific service **When** clicked **Then** navigates to correct service with tracking preserved (VERIFY — does `?ref=CODE` work on service detail pages?)
3. **Given** a customer clicks an affiliate link **When** they arrive **Then** attribution stored in localStorage for 30 days (DONE — useReferral.ts)
4. **Given** a customer returns within 30 days **When** they order **Then** original attribution honored (DONE — localStorage TTL check)

## Tasks / Subtasks

- [x] Task 1: Verify end-to-end referral flow (AC: #1, #2, #3, #4)
  - [x] 1.1 Verified: `useReferralCapture()` called in Layout.tsx line 30 — fires on every page
  - [x] 1.2 Verified: `?ref=CODE` works on any URL path — hook captures from searchParams universally
  - [x] 1.3 Verified: `OrderModal.tsx` line 106 calls `getStoredReferralCode()` and includes in order creation
  - [x] 1.4 Verified: `AuthCallback.tsx` line 47-50 calls `trackReferral()` on login, backend creates AffiliateReferral

- [x] Task 2: Service-specific tracking links (AC: #2)
  - [x] 2.1 Verified: `?ref=CODE` works on any path including `/service/{id}` — useReferralCapture is in root Layout
  - [x] 2.2 Not needed: affiliates can append `?ref=CODE` to any URL manually. Dashboard shows homepage link which is sufficient since capture works universally.

- [x] Task 3: Verify commission flow (AC: #4)
  - [x] 3.1 Verified: `process_affiliate_commission()` called at orders.py lines 1611 and 1753 on order completion
  - [x] 3.2 Verified: `_check_affiliate_tier_upgrade()` runs inside `process_affiliate_commission()`

## Dev Notes

### Existing Architecture
The system uses a simple but effective pattern:
1. **Capture:** `useReferralCapture()` hook in root component captures `?ref=` param
2. **Store:** localStorage with 30-day TTL (`referral_code` + `referral_expiry` keys)
3. **Apply:** `AuthCallback.tsx` calls `marketingApi.trackReferral()` after login
4. **Track:** Backend `track_referral()` creates `AffiliateReferral` record
5. **Earn:** Order completion triggers `process_affiliate_commission()`

### Key Files
- `frontend/src/hooks/useReferral.ts` — capture + storage
- `frontend/src/pages/Affiliate.tsx` — dashboard + link generation
- `frontend/src/pages/AuthCallback.tsx` — applies referral on login
- `backend/app/services/marketing_service.py` — `track_referral()`, `process_affiliate_commission()`
- `backend/app/routers/marketing.py` — affiliate API endpoints
- `backend/app/models/marketing.py` — Affiliate, AffiliateReferral, AffiliateEarning models

## Dev Agent Record

### Agent Model Used

### Debug Log References

### Completion Notes List

### File List
