import { api } from './client'

export interface SavedCharacter {
  id: string
  name: string
  realm: string
  region: string
  faction: string
  character_class: string | null
  is_default: boolean
}

export interface CreateCharacterData {
  name: string
  realm: string
  region: string
  faction: string
  character_class?: string
  is_default?: boolean
}

export interface UpdateCharacterData {
  name?: string
  realm?: string
  region?: string
  faction?: string
  character_class?: string | null
  is_default?: boolean
}

export interface Review {
  id: string
  order_id: string
  rating: number
  comment: string | null
  is_public: boolean
  customer_name: string
  booster_id: string | null
  booster_name: string | null
  /** How many boosters did the order: it counts for all of them. */
  team_size: number
  service_name: string
  created_at: string
  updated_at: string | null
  is_verified: boolean
  // Detailed feedback fields
  communication_rating: number | null
  speed_rating: number | null
  skill_rating: number | null
  would_recommend: boolean | null
}

export interface CreateReviewData {
  order_id: string
  rating: number
  comment?: string | null
  is_public?: boolean
  // Detailed feedback (survey)
  communication_rating?: number
  speed_rating?: number
  skill_rating?: number
  would_recommend?: boolean
}

export interface UpdateReviewData {
  rating?: number
  comment?: string | null
  is_public?: boolean
  communication_rating?: number
  speed_rating?: number
  skill_rating?: number
  would_recommend?: boolean
}

/** The reward for bringing a friend. The API writes the rule in words. */
export interface ReferralInfo {
  referral_code: string
  /** Whoever opens it has no code to write. Null while the reward is off. */
  link: string | null
  /** What a code gives now. Null while it is off. */
  reward: string | null
  how_it_works: string
  total_referrals: number
  total_reward: number
  referrals: Array<{
    username: string
    joined_at: string
    /** What the two were promised the day that the code was used. */
    promise: string
    /** The order that gives it was completed. */
    claimed: boolean
    reward: number
  }>
  /** The code that this customer used. */
  used: { promise: string; claimed: boolean; reward: number } | null
  can_use_code: boolean
}

export interface OrderProgress {
  id: string
  message: string
  progress_percent: number | null
  booster_name: string
  created_at: string
}

export interface BoosterBadge {
  key: string
  name: string
  icon: string
  description: string
}

export interface TrustBreakdownFactor {
  score: number
  weight: number
  label: string
}

export interface TrustBreakdown {
  completions: TrustBreakdownFactor
  rating: TrustBreakdownFactor
  response_time: TrustBreakdownFactor
  acceptance_rate: TrustBreakdownFactor
  account_age: TrustBreakdownFactor
}

export interface BoosterProfile {
  id: string
  discord_username: string
  discord_avatar: string | null
  booster_bio: string | null
  booster_specialties: string[]
  total_completed: number
  average_rating: number | null
  is_available: boolean
  badges: BoosterBadge[]
  trust_score: number | null
  trust_breakdown: TrustBreakdown | null
}

export interface BoosterReviewsResponse {
  reviews: Review[]
  total: number
  page: number
  page_size: number
}

export interface CustomerTierBenefit {
  tier: string
  display_name: string
  color: string
  min_completed_orders: number
  discount_percentage: number
  is_current: boolean
  is_next: boolean
}

export interface CustomerTierProgress {
  current_tier: string
  current_tier_display: string
  current_color: string
  current_discount: number
  total_orders: number
  completed_orders: number
  /** Of the completed ones, for a tier and for a milestone. */
  orders_that_count: number
  /** The price of the completed ones, with what they paid with balance. */
  total_gold_spent: number
  next_tier: string | null
  next_tier_display: string | null
  next_tier_orders_required: number | null
  /** To complete, for the next one. */
  orders_left: number | null
  orders_progress_pct: number
  tier_benefits: CustomerTierBenefit[]
}

export interface CustomerTierHistoryItem {
  id: string
  old_tier: string
  new_tier: string
  trigger: string
  triggered_by_name: string | null
  reason: string | null
  created_at: string
}

export interface CustomerTierHistoryPage {
  items: CustomerTierHistoryItem[]
  total_count: number
  page: number
  page_size: number
}

export interface CustomerDiscountPreview {
  tier: string
  tier_display: string
  discount_percentage: number
  color: string
  /** Until their first order: no new code is taken after it. */
  takes_code: boolean
}

export interface MilestoneAchievement {
  milestone: string
  label: string
  icon: string
  reward_type: string
  reward_value: number
  reward_applied: boolean
  achieved_at: string
}

export interface MilestoneProgress {
  milestone: string
  label: string
  icon: string
  order_threshold: number
  reward_type: string
  reward_value: number
  description: string | null
  is_achieved: boolean
  achieved_at: string | null
  orders_remaining: number
}

export interface CustomerMilestonesResponse {
  achievements: MilestoneAchievement[]
  available_milestones: MilestoneProgress[]
  /** The completed ones that count for them: not all of them do. */
  orders_that_count: number
}

export const customerApi = {
  // Loyalty Tier
  getTierProgress: () => api.get<CustomerTierProgress>('/customer/tier'),
  getTierHistory: (page?: number) => api.get<CustomerTierHistoryPage>('/customer/tier/history', { params: { page } }),
  getDiscountPreview: () => api.get<CustomerDiscountPreview>('/customer/discount-preview'),
  getLoyaltyBalance: () => api.get<{ has_balance: boolean; balance: number }>('/customer/loyalty-balance'),
  getMilestones: () => api.get<CustomerMilestonesResponse>('/customer/milestones'),

  // Saved Characters
  getCharacters: () => api.get('/customer/characters'),
  createCharacter: (data: CreateCharacterData) => api.post('/customer/characters', data),
  updateCharacter: (id: string, data: UpdateCharacterData) => api.patch(`/customer/characters/${id}`, data),
  deleteCharacter: (id: string) => api.delete(`/customer/characters/${id}`),

  // Reviews
  /** `with_text`: only the ones that say something. */
  getPublicReviews: (limit?: number, with_text?: boolean) => api.get('/customer/reviews', { params: { limit, with_text } }),
  createReview: (data: CreateReviewData) => api.post('/customer/reviews', data),
  updateReview: (reviewId: string, data: UpdateReviewData) => api.put(`/customer/reviews/${reviewId}`, data),
  checkHasReview: (orderId: string) => api.get(`/customer/orders/${orderId}/has-review`),
  getOrderReview: (orderId: string) => api.get(`/customer/orders/${orderId}/review`),

  // Referrals
  getReferralInfo: () => api.get<ReferralInfo>('/customer/referral'),
  applyReferralCode: (code: string) => api.post('/customer/referral/apply', null, { params: { code } }),
  /** What a code gives in the order window, which takes the ones of the affiliates too. It is refused with the reason. */
  checkOrderCode: (code: string) =>
    api.get<{ kind: 'affiliate' | 'friend'; message: string }>('/customer/referral/check', { params: { code } }),

  // Order Progress
  getOrderProgress: (orderId: string) => api.get(`/customer/orders/${orderId}/progress`),

  // Boosters
  getBoosters: (availableOnly?: boolean, gameId?: string) =>
    api.get('/customer/boosters', { params: { available_only: availableOnly, game_id: gameId } }),
  getBooster: (id: string) => api.get(`/customer/boosters/${id}`),
  getBoosterReviews: (boosterId: string, page?: number, pageSize?: number) =>
    api.get(`/customer/boosters/${boosterId}/reviews`, {
      params: { page, page_size: pageSize },
    }),
}
