# Story 11.3: Affiliate Referral Dashboard — Enhancement

Status: done

## Story

As an affiliate,
I want to view my referral dashboard with conversion stats and earnings,
so that I can track the effectiveness of my referral efforts and my income.

## Context: What Already Exists

**Backend:**
- `GET /marketing/affiliate/me` returns: affiliate profile, tier info, recent 20 earnings, stats (total_referrals, successful_referrals, total_earnings, available_balance)
- AffiliateReferral model tracks: referred_user_id, has_purchased, total_purchases, total_gold_spent

**Frontend (`Affiliate.tsx`):**
- 3 stat cards: Successful Referrals, Total Earnings, Available Balance
- Referral link + copy button + custom code setter
- No referral history list, no date range filter, no empty state for zero referrals

**Gaps to fill:**
1. Add referral history list with per-referral details
2. Add conversion rate stat (successful/total)
3. Add date range filter for earnings
4. Add empty state with sharing instructions

## Acceptance Criteria

1. **Given** affiliate navigates to dashboard **When** loads **Then** summary cards show: total referrals, conversions, conversion rate, pending earnings, confirmed earnings
2. **Given** affiliate views detail section **When** scrolls down **Then** referral list shows: date, anonymized customer, order status, gold, commission
3. **Given** affiliate selects date range **When** applied **Then** metrics + list update for that period
4. **Given** no referrals **When** views dashboard **Then** empty state with sharing instructions

## Tasks / Subtasks

- [ ] Task 1: Enhance backend dashboard endpoint (AC: #1, #2, #3)
  - [ ] 1.1 Add `referrals` list to dashboard response — AffiliateReferral records with anonymized customer names
  - [ ] 1.2 Add `pending_earnings` and `confirmed_earnings` breakdown (sum by status)
  - [ ] 1.3 Add optional `date_from` / `date_to` query params to filter earnings and referrals
  - [ ] 1.4 Add `conversion_rate` computed field (successful_referrals / total_referrals * 100)

- [ ] Task 2: Enhance frontend dashboard UI (AC: #1, #2, #3, #4)
  - [ ] 2.1 Add 2 more stat cards: Conversion Rate (%), Pending Earnings
  - [ ] 2.2 Add referral history table below stats (date, customer anonymized, purchased?, gold spent, commission)
  - [ ] 2.3 Add date range picker (TanStack Query with date params)
  - [ ] 2.4 Add empty state when no referrals: "Share your link to start earning!"

## Dev Notes

### Backend Response Enhancement
Current response from `get_affiliate_dashboard()` has `recent_earnings` (last 20). Enhance to also include:
```python
{
    "referrals": [
        {"id": "...", "customer_name": "User***123", "created_at": "...", "has_purchased": true, "total_purchases": 3, "total_gold_spent": 150000}
    ],
    "pending_earnings": 5000,
    "confirmed_earnings": 25000,
    "conversion_rate": 65.0,
}
```

### Customer Anonymization
Don't expose full discord_username of referred customers. Show first 4 chars + `***`: `"MaleS***"`.

### Key Files
- `backend/app/services/marketing_service.py` — `get_affiliate_dashboard()`
- `backend/app/routers/marketing.py` — dashboard endpoint
- `frontend/src/pages/Affiliate.tsx` — dashboard UI

## Dev Agent Record

### Agent Model Used

### Debug Log References

### Completion Notes List

### File List
