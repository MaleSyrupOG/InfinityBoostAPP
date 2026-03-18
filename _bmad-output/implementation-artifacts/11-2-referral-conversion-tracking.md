# Story 11.2: Referral Conversion Tracking — Commission Reversal Gap Fill

Status: done

## Story

As a system,
I want to track affiliate referral conversions and calculate commissions,
so that affiliates are accurately compensated for customers they bring to the platform.

## Context: What Already Exists

**Fully implemented:**
- `track_referral()` — creates AffiliateReferral on order creation with affiliate attribution
- `process_affiliate_commission()` — on order completion: creates AffiliateEarning, updates affiliate stats, checks tier upgrade
- `has_purchased` flag + `successful_referrals` counter updated on first purchase
- `AffiliateEarning` model with status: pending → approved → paid → cancelled

**Missing (AC #4):**
- Commission reversal when an order is cancelled/refunded — no code handles this
- No `reverse_affiliate_commission()` function exists

## Acceptance Criteria

1. **Given** customer with affiliate attribution places order **When** created **Then** affiliate ID recorded (DONE)
2. **Given** converted referral completes **When** order completes **Then** commission calculated + PENDING record created (DONE)
3. **Given** conversion recorded **When** processed **Then** affiliate conversion count incremented (DONE)
4. **Given** referred order cancelled/refunded **When** processed **Then** commission reversed + conversion marked reversed (MISSING)

## Tasks / Subtasks

- [x] Task 1: Verify existing conversion tracking (AC: #1, #2, #3) — ALL DONE
- [x] Task 2: Implement commission reversal on order cancellation (AC: #4)
  - [x] 2.1 Added `reverse_affiliate_commission()` to marketing_service.py — sets earning to cancelled, decrements stats
  - [x] 2.2 Called on customer order cancellation (orders.py) and on full refund dispute resolution (operations.py)
  - [x] 2.3 AffiliateEarning status set to 'cancelled', affiliate balance/earnings/gold decremented (floor at 0)
  - [x] 2.4 Referral purchase count decremented; has_purchased flag preserved (they did purchase, just got refunded)

## Dev Notes

### Key Files
- `backend/app/services/marketing_service.py` — add `reverse_affiliate_commission()`
- `backend/app/routers/orders.py` — call reversal on cancellation
- `backend/app/routers/operations.py` — call reversal on dispute refund
- `backend/app/models/marketing.py` — AffiliateEarning status enum

## Dev Agent Record

### Agent Model Used
Claude Opus 4.6

### Debug Log References

### Completion Notes List

### File List
