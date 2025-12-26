import axios from 'axios'

const API_URL = import.meta.env.VITE_API_URL || '/api'

export const api = axios.create({
  baseURL: API_URL,
  headers: {
    'Content-Type': 'application/json',
  },
})

// Add auth token to requests
api.interceptors.request.use((config) => {
  const token = localStorage.getItem('token')
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

// Handle auth errors
api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401) {
      localStorage.removeItem('token')
      window.location.href = '/'
    }
    return Promise.reject(error)
  }
)

// Auth
export const authApi = {
  discordCallback: (code: string, redirectUri: string) =>
    api.post('/auth/discord', null, { params: { code, redirect_uri: redirectUri } }),
  getMe: () => api.get('/auth/me'),
  updateMe: (data: { battle_tag?: string; email?: string }) =>
    api.patch('/auth/me', data),
}

// Services
export const servicesApi = {
  list: (category?: string) =>
    api.get('/services', { params: { category, active_only: true } }),
  listAll: (category?: string) =>
    api.get('/services', { params: { category, active_only: false } }),
  get: (id: string) => api.get(`/services/${id}`),
  create: (data: CreateServiceData) => api.post('/services', data),
  update: (id: string, data: Partial<CreateServiceData>) =>
    api.put(`/services/${id}`, data),
  delete: (id: string) => api.delete(`/services/${id}`),
  uploadImage: (id: string, file: File) => {
    const formData = new FormData()
    formData.append('file', file)
    return api.post(`/services/${id}/image`, formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    })
  },
  deleteImage: (id: string) => api.delete(`/services/${id}/image`),
  // Import/Export
  exportJson: (category?: string, includeInactive: boolean = true) =>
    api.get('/services/export/json', { params: { category, include_inactive: includeInactive } }),
  importJson: (file: File, updateExisting: boolean = false) => {
    const formData = new FormData()
    formData.append('file', file)
    return api.post('/services/import/json', formData, {
      params: { update_existing: updateExisting },
      headers: { 'Content-Type': 'multipart/form-data' },
    })
  },
  getImportTemplate: () => api.get('/services/import/template'),
}

// Orders
export const ordersApi = {
  list: (params?: { status?: string; page?: number; page_size?: number; my_orders?: boolean }) =>
    api.get('/orders', { params }),
  get: (id: string) => api.get(`/orders/${id}`),
  lookup: (orderNumber: string) => api.get(`/orders/lookup/${orderNumber}`),
  create: (data: CreateOrderData) => api.post('/orders', data),
  update: (id: string, data: UpdateOrderData) => api.patch(`/orders/${id}`, data),
  complete: (id: string) => api.post(`/orders/${id}/complete`),
  // Roll system
  getActiveRolls: () => api.get('/orders/rolling/active'),
  roll: (id: string) => api.post(`/orders/${id}/roll`),
  getRolls: (id: string) => api.get(`/orders/${id}/rolls`),
  startRoll: (id: string, durationMinutes: number = 5) =>
    api.post(`/orders/${id}/start-roll`, { roll_duration_minutes: durationMinutes }),
  endRoll: (id: string) => api.post(`/orders/${id}/end-roll`),
}

// Admin
export const adminApi = {
  getStats: () => api.get('/admin/stats'),
  listUsers: (role?: string) => api.get('/admin/users', { params: { role } }),
  updateUser: (id: string, data: { role?: string; is_available?: boolean; is_banned?: boolean; ban_reason?: string }) =>
    api.patch(`/admin/users/${id}`, data),
  banUser: (id: string, ban: boolean, reason?: string) =>
    api.post(`/admin/users/${id}/ban`, null, { params: { ban, reason } }),
  deleteUser: (id: string) =>
    api.delete(`/admin/users/${id}`),
  listBoosters: (availableOnly?: boolean) =>
    api.get('/admin/boosters', { params: { available_only: availableOnly } }),
  assignBooster: (orderId: string, boosterId: string) =>
    api.post(`/admin/orders/${orderId}/assign`, null, { params: { booster_id: boosterId } }),
  recordTransaction: (data: CreateTransactionData) =>
    api.post('/transactions', data),
  listTransactions: (params?: { order_id?: string; page?: number; page_size?: number }) =>
    api.get('/transactions', { params }),
  getTransactionStats: () =>
    api.get('/transactions/stats/summary'),
  getBoosterEarnings: () =>
    api.get('/admin/booster-earnings'),
  getAdvertiserEarnings: () =>
    api.get('/admin/advertiser-earnings'),
  getReviews: () =>
    api.get('/admin/reviews'),

  // Audit Logs
  getAuditLogs: (params?: { action?: string; user_id?: string; resource_type?: string; limit?: number; offset?: number }) =>
    api.get('/admin/audit-logs', { params }),
  getAuditActions: () =>
    api.get('/admin/audit-logs/actions'),
  getResourceTypes: () =>
    api.get('/admin/audit-logs/resource-types'),

  // Webhooks
  getWebhooks: (activeOnly?: boolean) =>
    api.get('/admin/webhooks', { params: { active_only: activeOnly } }),
  createWebhook: (data: { name: string; url: string; events: string[]; secret?: string; description?: string }) =>
    api.post('/admin/webhooks', data),
  updateWebhook: (id: string, data: { name?: string; url?: string; events?: string[]; secret?: string; description?: string; is_active?: boolean }) =>
    api.patch(`/admin/webhooks/${id}`, data),
  deleteWebhook: (id: string) =>
    api.delete(`/admin/webhooks/${id}`),
  getWebhookEventTypes: () =>
    api.get('/admin/webhooks/event-types'),
  getWebhookDeliveries: (webhookId: string, params?: { status?: string; limit?: number; offset?: number }) =>
    api.get(`/admin/webhooks/${webhookId}/deliveries`, { params }),
  testWebhook: (webhookId: string) =>
    api.post(`/admin/webhooks/${webhookId}/test`),

  // Bulk Import
  bulkImportOrders: (file: File) => {
    const formData = new FormData()
    formData.append('file', file)
    return api.post('/admin/bulk-import/orders', formData, {
      headers: { 'Content-Type': 'multipart/form-data' }
    })
  },
  getBulkImportTemplate: () =>
    api.get('/admin/bulk-import/template'),
}

// Customer
export const customerApi = {
  // Saved Characters
  getCharacters: () => api.get('/customer/characters'),
  createCharacter: (data: CreateCharacterData) => api.post('/customer/characters', data),
  deleteCharacter: (id: string) => api.delete(`/customer/characters/${id}`),

  // Reviews
  getPublicReviews: (limit?: number) => api.get('/customer/reviews', { params: { limit } }),
  createReview: (data: CreateReviewData) => api.post('/customer/reviews', data),
  checkHasReview: (orderId: string) => api.get(`/customer/orders/${orderId}/has-review`),

  // Referrals
  getReferralInfo: () => api.get('/customer/referral'),
  applyReferralCode: (code: string) => api.post('/customer/referral/apply', null, { params: { code } }),

  // Order Progress
  getOrderProgress: (orderId: string) => api.get(`/customer/orders/${orderId}/progress`),

  // Boosters
  getBoosters: (availableOnly?: boolean) =>
    api.get('/customer/boosters', { params: { available_only: availableOnly } }),
  getBooster: (id: string) => api.get(`/customer/boosters/${id}`),
}

// Notifications
export const notificationsApi = {
  list: (params?: { unread_only?: boolean; page?: number; page_size?: number }) =>
    api.get('/notifications', { params }),
  getUnreadCount: () => api.get('/notifications/unread-count'),
  markAsRead: (id: string) => api.post(`/notifications/${id}/read`),
  markAllAsRead: () => api.post('/notifications/read-all'),
  delete: (id: string) => api.delete(`/notifications/${id}`),
}

// Booster Payments (secure payment code verification)
export const boosterPaymentsApi = {
  // Admin endpoints
  initiate: (data: { booster_id: string; amount: number; notes?: string; order_ids?: string[] }) =>
    api.post('/booster-payments/initiate', data),
  markSent: (paymentId: string) =>
    api.post(`/booster-payments/${paymentId}/mark-sent`),
  getCode: (paymentId: string) =>
    api.get(`/booster-payments/${paymentId}/code`),
  cancel: (paymentId: string) =>
    api.post(`/booster-payments/${paymentId}/cancel`),
  list: (params?: { status?: string; booster_id?: string; page?: number; page_size?: number }) =>
    api.get('/booster-payments', { params }),

  // Booster endpoints
  getMyPayments: () => api.get('/booster-payments/my-payments'),
  confirm: (paymentCode: string) =>
    api.post('/booster-payments/confirm', { payment_code: paymentCode }),
}

// Types
export interface User {
  id: string
  discord_id: string
  discord_username: string
  discord_avatar: string | null
  battle_tag: string | null
  email: string | null
  role: 'customer' | 'booster' | 'advertiser' | 'admin'
  is_available: boolean
  is_banned: boolean
  ban_reason: string | null
  is_guild_member: boolean
  discord_roles: string | null  // JSON array of Discord role IDs for multi-role access
  referral_code: string | null
  total_completed: number
  average_rating: number | null
  email_order_updates?: boolean
  email_marketing?: boolean
  created_at: string
  updated_at: string
}

export interface Service {
  id: string
  name: string
  category: string
  description: string
  price_eu: number
  price_us: number
  price_kr: number
  price_tw: number
  is_active: boolean
  image_url: string | null
  sort_order: number
  created_at: string
  options: ServiceOption[]
}

export interface ServiceOption {
  id: string
  service_id: string
  name: string
  option_type: 'select' | 'number' | 'boolean'
  choices: { items: { value: string; label: string; price_modifier: number }[] } | null
  min_value: number | null
  max_value: number | null
  price_per_unit: number | null
  boolean_price: number | null
  is_required: boolean
  sort_order: number
}

export interface Order {
  id: string
  order_number: string
  customer_id: string
  booster_id: string | null
  advertiser_id: string | null
  service_id: string
  status: 'pending' | 'confirmed' | 'rolling' | 'in_progress' | 'completed' | 'cancelled'
  total_gold: number
  gold_paid: number
  selected_options: Record<string, unknown> | null
  character_name: string
  character_realm: string
  character_class: string | null
  faction: 'alliance' | 'horde'
  region: 'eu' | 'us' | 'kr' | 'tw'
  notes: string | null
  discord_channel_id: string | null
  created_at: string
  updated_at: string
  completed_at: string | null
  // Roll system fields
  roll_ends_at: string | null
  roll_count: number
  service_name?: string
  // Customer Discord info
  customer_discord_username?: string | null
  customer_discord_avatar?: string | null
}

export interface CreateServiceData {
  name: string
  category: string
  description: string
  price_eu: number
  price_us: number
  price_kr: number
  price_tw: number
  is_active?: boolean
  image_url?: string
  sort_order?: number
}

export interface CreateOrderData {
  service_id?: string  // Optional for bundle orders
  bundle_id?: string   // For bundle orders
  character_name: string
  character_realm: string
  character_class?: string
  faction: 'alliance' | 'horde'
  region: 'eu' | 'us' | 'kr' | 'tw'
  selected_options?: Record<string, unknown>
  notes?: string
  referral_code?: string
  use_affiliate_balance?: boolean  // Apply affiliate balance as discount
  affiliate_balance_amount?: number  // Specific amount to use (optional)
}

export interface UpdateOrderData {
  status?: string
  booster_id?: string
  notes?: string
  discord_channel_id?: string
}

export interface CreateTransactionData {
  order_id: string
  type: 'payment' | 'refund'
  gold_amount: number
  character_received: string
  realm_received: string
  notes?: string
  total_gold?: number  // Override order total (for price negotiations)
}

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

export interface Review {
  id: string
  order_id: string
  rating: number
  comment: string | null
  is_public: boolean
  customer_name: string
  booster_name: string | null
  service_name: string
  created_at: string
  // Detailed feedback fields
  communication_rating: number | null
  speed_rating: number | null
  skill_rating: number | null
  would_recommend: boolean | null
}

export interface CreateReviewData {
  order_id: string
  rating: number
  comment?: string
  is_public?: boolean
  // Detailed feedback (survey)
  communication_rating?: number
  speed_rating?: number
  skill_rating?: number
  would_recommend?: boolean
}

export interface ReferralInfo {
  referral_code: string
  total_referrals: number
  total_reward: number
  referrals: Array<{
    username: string
    joined_at: string
    reward: number
  }>
}

export interface OrderProgress {
  id: string
  message: string
  progress_percent: number | null
  booster_name: string
  created_at: string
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
}

export interface Notification {
  id: string
  type: string
  title: string
  message: string
  is_read: boolean
  order_number: string | null
  created_at: string
}

// Booster Applications
export interface BoosterApplication {
  id: string
  discord_id: string
  discord_username: string
  character_name: string
  character_realm: string
  region: string
  experience_description: string
  specialties: string[]
  hours_per_week: number
  raiderio_url: string | null
  warcraftlogs_url: string | null
  payment_preference: 'trade' | 'mail' | 'auction'
  status: 'pending' | 'reviewing' | 'approved' | 'rejected'
  reviewed_by: string | null
  reviewed_at: string | null
  admin_notes: string | null
  created_at: string
  updated_at: string
}

export interface CreateBoosterApplication {
  discord_id: string
  discord_username: string
  character_name: string
  character_realm: string
  region: string
  experience_description: string
  specialties: string[]
  hours_per_week: number
  raiderio_url?: string
  warcraftlogs_url?: string
  payment_preference: 'trade' | 'mail' | 'auction'
}

export interface BoosterApplicationStatusCheck {
  has_applied: boolean
  status: 'pending' | 'reviewing' | 'approved' | 'rejected' | null
  applied_at: string | null
}

export interface BoosterApplicationReview {
  approved: boolean
  admin_notes?: string
}

export interface BoosterApplicationStats {
  pending: number
  reviewing: number
  approved: number
  rejected: number
  total: number
}

// Admin Reviews
export interface AdminReview {
  id: string
  order_id: string
  order_number: string | null
  customer_id: string
  customer_name: string
  customer_avatar: string | null
  booster_id: string | null
  booster_name: string | null
  booster_avatar: string | null
  service_name: string
  rating: number
  communication_rating: number | null
  speed_rating: number | null
  skill_rating: number | null
  would_recommend: boolean | null
  comment: string | null
  is_public: boolean
  created_at: string
}

export interface AdminReviewStats {
  total_reviews: number
  average_rating: number
  average_communication: number
  average_speed: number
  average_skill: number
  recommend_rate: number
  rating_distribution: Record<number, number>
}

export const boosterApplicationsApi = {
  submit: (data: CreateBoosterApplication) =>
    api.post<BoosterApplication>('/booster-applications', data),
  checkStatus: (discordId: string) =>
    api.get<BoosterApplicationStatusCheck>(`/booster-applications/check/${discordId}`),
  // Admin endpoints
  list: (status?: string) =>
    api.get<BoosterApplication[]>('/admin/booster-applications', { params: { status } }),
  getStats: () =>
    api.get<BoosterApplicationStats>('/admin/booster-applications/stats'),
  get: (id: string) =>
    api.get<BoosterApplication>(`/admin/booster-applications/${id}`),
  review: (id: string, data: BoosterApplicationReview) =>
    api.patch<BoosterApplication>(`/admin/booster-applications/${id}/review`, data),
  delete: (id: string) =>
    api.delete(`/admin/booster-applications/${id}`),
}

// ==================== CUSTOMER EXPERIENCE ====================

// Order Favorites
export interface OrderFavorite {
  id: string
  name: string
  service_id: string
  service_name: string
  character_name: string
  character_realm: string
  character_class: string | null
  faction: string
  region: string
  selected_options: Record<string, unknown> | null
  times_used: number
  last_used_at: string | null
  created_at: string
}

export interface CreateFavoriteData {
  name: string
  service_id: string
  character_name: string
  character_realm: string
  character_class?: string
  faction: string
  region: string
  selected_options?: Record<string, unknown>
}

// Live Tracking
export interface LiveTracking {
  order_id: string
  order_number: string
  current_step: string | null
  step_name: string
  step_description: string
  step_order: number
  total_steps: number
  step_updated_at: string | null
  started_at: string | null
  estimated_completion: string | null
  service_name: string
}

// ETA
export interface OrderETA {
  order_id: string
  started_at: string | null
  estimated_minutes: number | null
  estimated_completion: string | null
  elapsed_minutes: number | null
  remaining_minutes: number | null
  progress_percent: number | null
}

// Screenshots
export interface OrderScreenshot {
  id: string
  order_id: string
  image_url: string
  caption: string | null
  booster_name: string
  created_at: string
}

export const customerExperienceApi = {
  // Order Favorites
  getFavorites: () => api.get<OrderFavorite[]>('/customer/favorites'),
  createFavorite: (data: CreateFavoriteData) => api.post<OrderFavorite>('/customer/favorites', data),
  deleteFavorite: (id: string) => api.delete(`/customer/favorites/${id}`),
  reorderFromFavorite: (favoriteId: string, notes?: string) =>
    api.post(`/customer/favorites/${favoriteId}/reorder`, null, { params: { notes } }),

  // Live Tracking
  getTracking: (orderId: string) => api.get<LiveTracking>(`/orders/${orderId}/tracking`),
  updateTracking: (orderId: string, step: string) =>
    api.patch(`/orders/${orderId}/tracking`, { step }),

  // ETA
  getETA: (orderId: string) => api.get<OrderETA>(`/orders/${orderId}/eta`),

  // Screenshots
  getScreenshots: (orderId: string) => api.get<OrderScreenshot[]>(`/orders/${orderId}/screenshots`),
  uploadScreenshot: (orderId: string, file: File, caption?: string) => {
    const formData = new FormData()
    formData.append('file', file)
    if (caption) formData.append('caption', caption)
    return api.post<OrderScreenshot>(`/orders/${orderId}/screenshots`, formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    })
  },
  deleteScreenshot: (orderId: string, screenshotId: string) =>
    api.delete(`/orders/${orderId}/screenshots/${screenshotId}`),
}

// ==================== GAMIFICATION ====================

// Badge types
export interface Badge {
  badge_type: string
  name: string
  description: string
  icon: string
  rarity: 'common' | 'uncommon' | 'rare' | 'epic' | 'legendary'
  gold_reward: number
  earned?: boolean
  earned_at?: string
}

// Booster rank types
export interface BoosterRankInfo {
  rank: string
  name: string
  description: string
  icon: string
  min_orders: number
  min_rating: number
  color: string
  perk: string
}

export interface BoosterStatsData {
  rank: string
  rank_info: BoosterRankInfo
  total_orders: number
  total_gold_earned: number
  average_completion_time: number | null
  on_time_rate: number
  weekly_orders: number
  monthly_orders: number
  average_rating: number | null
}

// Daily reward types
export interface DailyRewardDay {
  day: number
  type: string
  value: number
  description: string
}

export interface DailyRewardStatus {
  can_claim: boolean
  current_streak: number
  longest_streak: number
  last_login: string | null
  next_reward_day: number
  next_reward: DailyRewardDay
  weekly_rewards: DailyRewardDay[]
  gold_credit: number
  spin_tokens: number
}

export interface DailyRewardClaim {
  day: number
  streak: number
  longest_streak: number
  reward: DailyRewardDay
  gold_credit: number
  spin_tokens: number
}

// Spin the wheel types
export interface SpinPrizeInfo {
  name: string
  description: string
  icon: string
  weight: number
  value: number
  color: string
}

export interface SpinResult {
  prize: string
  prize_info: SpinPrizeInfo
  gold_credit: number
  spin_tokens: number
}

export interface SpinHistoryItem {
  id: string
  prize: string
  prize_info: SpinPrizeInfo
  spin_type: string
  spun_at: string
}

// Discount types
export interface UserDiscount {
  id: string
  discount_type: 'percentage' | 'flat'
  discount_value: number
  source: string
  expires_at: string | null
}

// Leaderboard types
export interface LeaderboardEntry {
  user_id: string
  username: string
  avatar: string | null
  rank: string
  rank_info: BoosterRankInfo
  orders: number
  gold_earned: number
  total_orders: number
  average_rating: number | null
}

// Gamification summary
export interface GamificationSummary {
  badges: {
    count: number
    recent: Badge[]
  }
  daily: {
    can_claim: boolean
    streak: number
    spin_tokens: number
  }
  rewards: {
    gold_credit: number
    discounts_available: number
  }
  booster: {
    rank: string
    rank_info: BoosterRankInfo
    total_orders: number
  } | null
}

export const gamificationApi = {
  // Badges
  getMyBadges: () => api.get<{ badges: Badge[] }>('/gamification/badges'),
  getAllBadges: () => api.get<{ badges: Badge[] }>('/gamification/badges/all'),
  getBadgeDefinitions: () => api.get<{ badges: Badge[] }>('/gamification/badges/definitions'),
  checkBadges: () => api.post<{ awarded: Badge[] }>('/gamification/badges/check'),

  // Booster ranks
  getBoosterStats: () => api.get<BoosterStatsData>('/gamification/booster/stats'),
  getLeaderboard: (period: 'weekly' | 'monthly' = 'weekly') =>
    api.get<{ leaderboard: LeaderboardEntry[]; period: string }>('/gamification/booster/leaderboard', { params: { period } }),
  getRankDefinitions: () => api.get<{ ranks: BoosterRankInfo[] }>('/gamification/booster/ranks'),

  // Daily rewards
  getDailyStatus: () => api.get<DailyRewardStatus>('/gamification/daily'),
  claimDailyReward: () => api.post<DailyRewardClaim>('/gamification/daily/claim'),

  // Spin the wheel
  spin: (spinType: 'token' | 'order_completion', orderId?: string) =>
    api.post<SpinResult>('/gamification/spin', { spin_type: spinType, order_id: orderId }),
  getSpinHistory: (limit?: number) =>
    api.get<{ history: SpinHistoryItem[] }>('/gamification/spin/history', { params: { limit } }),
  getSpinPrizes: () => api.get<{ prizes: SpinPrizeInfo[] }>('/gamification/spin/prizes'),
  getAvailableSpins: () => api.get<{ spin_tokens: number }>('/gamification/spin/available'),

  // Discounts & credits
  getDiscounts: () => api.get<{ discounts: UserDiscount[] }>('/gamification/discounts'),
  getCredit: () => api.get<{ gold_credit: number }>('/gamification/credit'),

  // Summary
  getSummary: () => api.get<GamificationSummary>('/gamification/summary'),
}

// ==================== MARKETING ====================

// Bundle types
export interface BundleItem {
  id: string
  service_id: string
  service_name: string
  service_description?: string
  quantity: number
  preset_options: Record<string, unknown> | null
}

export interface Bundle {
  id: string
  name: string
  description: string
  image_url: string | null
  discount_type: 'percentage' | 'flat'
  discount_value: number
  price: number
  price_eu: number
  price_us: number
  is_active: boolean
  starts_at: string | null
  ends_at: string | null
  max_purchases: number | null
  times_purchased: number
  is_available: boolean
  items: BundleItem[]
}

// Flash Sale types
export interface FlashSale {
  id: string
  name: string
  description: string | null
  banner_image_url: string | null
  discount_type: 'percentage' | 'flat'
  discount_value: number
  applies_to: 'all' | 'category' | 'services'
  category: string | null
  service_ids: string[] | null
  starts_at: string
  ends_at: string
  is_active: boolean
  times_used: number
  time_remaining_seconds: number
  is_available: boolean
}

// Affiliate types
export interface AffiliateTier {
  tier: string
  name: string
  min_referrals: number
  min_total_gold: number
  commission_rate: number
  color: string
  perks: string[]
}

export interface AffiliateProfile {
  id: string
  referral_code: string
  custom_code: string | null
  active_code: string
  tier: string
  tier_info: AffiliateTier
  next_tier: AffiliateTier | null
  total_referrals: number
  successful_referrals: number
  total_gold_generated: number
  total_earnings: number
  available_balance: number
  lifetime_payouts: number
  is_active: boolean
  is_verified: boolean
  referral_link: string
}

export interface AffiliateEarning {
  id: string
  order_gold: number
  commission_rate: number
  commission_gold: number
  status: string
  created_at: string
}

// Gift Card types
export interface GiftCardDenomination {
  value: number
  label: string
  bonus: number
}

export interface GiftCard {
  id: string
  code: string
  initial_value: number
  current_balance: number
  is_active: boolean
  expires_at: string | null
  redeemed: boolean
  is_mine?: boolean
  created_at: string
}

export interface AdminGiftCard {
  id: string
  code: string
  initial_value: number
  current_balance: number
  is_active: boolean
  purchased_by: string | null
  purchased_by_id: string | null
  redeemed_by: string | null
  redeemed_by_id: string | null
  redeemed_at: string | null
  recipient_name: string | null
  recipient_email: string | null
  gift_message: string | null
  admin_created: boolean
  admin_reason: string | null
  order_id: string | null
  expires_at: string | null
  created_at: string
}

export interface AdminGiftCardStats {
  total_cards: number
  total_value_issued: number
  total_redeemed: number
  total_active_balance: number
}

// Seasonal Event types
export interface EventSpecialService {
  id: string
  service_id: string
  service_name: string
  special_discount: number | null
}

export interface EventReward {
  id: string
  name: string
  description: string
  icon: string | null
  trigger_type: string
  trigger_value: number | null
  reward_type: string
  reward_value: number
  times_claimed: number
}

export interface SeasonalEvent {
  id: string
  name: string
  description: string
  theme: string
  banner_image_url: string | null
  theme_colors: { primary?: string; secondary?: string; accent?: string } | null
  starts_at: string
  ends_at: string
  global_discount_type: string | null
  global_discount_value: number | null
  is_running: boolean
  time_remaining_seconds: number
  special_services: EventSpecialService[]
  rewards: EventReward[]
}

export const marketingApi = {
  // Bundles
  getBundles: (region: string = 'eu') =>
    api.get<{ bundles: Bundle[] }>('/marketing/bundles', { params: { region } }),
  getBundle: (id: string, region: string = 'eu') =>
    api.get<Bundle>(`/marketing/bundles/${id}`, { params: { region } }),
  createBundle: (data: {
    name: string
    description: string
    discount_type: string
    discount_value: number
    service_items: Array<{ service_id: string; quantity?: number; preset_options?: Record<string, unknown> }>
    price_eu: number
    price_us: number
    price_kr?: number
    price_tw?: number
    image_url?: string
    starts_at?: string
    ends_at?: string
    max_purchases?: number
  }) => api.post('/marketing/bundles', data),
  getAllBundles: () =>
    api.get<{ bundles: Bundle[] }>('/marketing/bundles/all'),
  updateBundle: (id: string, data: {
    name?: string
    description?: string
    discount_type?: string
    discount_value?: number
    service_items?: Array<{ service_id: string; quantity?: number; preset_options?: Record<string, unknown> }>
    price_eu?: number
    price_us?: number
    price_kr?: number
    price_tw?: number
    image_url?: string
    is_active?: boolean
    starts_at?: string | null
    ends_at?: string | null
    max_purchases?: number | null
  }) => api.put(`/marketing/bundles/${id}`, data),
  deleteBundle: (id: string) =>
    api.delete(`/marketing/bundles/${id}`),

  // Flash Sales
  getFlashSales: (homepageOnly: boolean = false) =>
    api.get<{ flash_sales: FlashSale[] }>('/marketing/flash-sales', { params: { homepage_only: homepageOnly } }),
  getFlashSaleForService: (serviceId: string, category?: string) =>
    api.get<{ has_sale: boolean; sale: FlashSale | null }>(`/marketing/flash-sales/for-service/${serviceId}`, { params: { category } }),
  createFlashSale: (data: {
    name: string
    description?: string
    banner_image_url?: string
    discount_type: string
    discount_value: number
    applies_to?: string
    category?: string
    service_ids?: string[]
    starts_at: string
    ends_at: string
    max_uses?: number
    show_on_homepage?: boolean
    homepage_priority?: number
  }) => api.post('/marketing/flash-sales', data),

  // Affiliates
  getAffiliateTiers: () =>
    api.get<{ tiers: AffiliateTier[] }>('/marketing/affiliate/tiers'),
  getMyAffiliate: () =>
    api.get<{ enrolled: boolean; affiliate?: AffiliateProfile; recent_earnings?: AffiliateEarning[] }>('/marketing/affiliate/me'),
  getAffiliateBalance: () =>
    api.get<{ has_balance: boolean; balance: number }>('/marketing/affiliate/balance'),
  enrollAsAffiliate: (data?: { website_url?: string; social_media?: Record<string, string> }) =>
    api.post<{ id: string; referral_code: string }>('/marketing/affiliate/enroll', data || {}),
  setCustomCode: (code: string) =>
    api.post<{ message: string; code: string }>('/marketing/affiliate/custom-code', { code }),
  trackReferral: (code: string, source?: string) =>
    api.post('/marketing/affiliate/track-referral', { code, source }),

  // Gift Cards
  getGiftCardDenominations: () =>
    api.get<{ denominations: GiftCardDenomination[] }>('/marketing/gift-cards/denominations'),
  getMyGiftCards: () =>
    api.get<{ gift_cards: GiftCard[] }>('/marketing/gift-cards/my'),
  purchaseGiftCard: (data: {
    value: number
    recipient_email?: string
    recipient_name?: string
    gift_message?: string
  }) => api.post<{ id: string; code: string; value: number }>('/marketing/gift-cards/purchase', data),
  redeemGiftCard: (code: string) =>
    api.post<{ message: string; value_added: number }>('/marketing/gift-cards/redeem', { code }),
  checkGiftCardBalance: (code: string) =>
    api.get<{ code: string; current_balance: number; is_active: boolean; expires_at: string | null; redeemed: boolean }>(`/marketing/gift-cards/${code}/balance`),

  // Admin Gift Cards
  adminGetAllGiftCards: (status?: string) =>
    api.get<{ gift_cards: AdminGiftCard[]; stats: AdminGiftCardStats }>('/marketing/gift-cards/admin/all', { params: { status } }),
  adminCreateGiftCards: (data: {
    value: number
    quantity?: number
    recipient_email?: string
    recipient_name?: string
    gift_message?: string
    reason?: string
  }) => api.post<{ message: string; cards: { id: string; code: string; value: number }[] }>('/marketing/gift-cards/admin/create', data),

  // Seasonal Events
  getActiveEvents: () =>
    api.get<{ events: SeasonalEvent[] }>('/marketing/events'),
  getEvent: (id: string) =>
    api.get<SeasonalEvent>(`/marketing/events/${id}`),
  createEvent: (data: {
    name: string
    description: string
    theme: string
    starts_at: string
    ends_at: string
    banner_image_url?: string
    theme_colors?: Record<string, string>
    global_discount_type?: string
    global_discount_value?: number
  }) => api.post('/marketing/events', data),
  addEventReward: (eventId: string, data: {
    name: string
    description: string
    icon?: string
    trigger_type: string
    trigger_value?: number
    reward_type: string
    reward_value: number
    max_claims?: number
    total_max_claims?: number
  }) => api.post(`/marketing/events/${eventId}/rewards`, data),
  claimEventReward: (rewardId: string) =>
    api.post(`/marketing/events/rewards/${rewardId}/claim`),
}

// ==================== ANALYTICS ====================

// Analytics types
export interface AnalyticsSummary {
  today: {
    orders: number
    revenue: number
  }
  this_week: {
    orders: number
    revenue: number
  }
  this_month: {
    orders: number
    revenue: number
  }
  active_orders: number
}

export interface RevenueAnalytics {
  period_days: number
  total_revenue: number
  total_orders: number
  average_order_value: number
  revenue_change_percent: number
  daily: Array<{ date: string; revenue: number }>
  weekly: Array<{ week: string; revenue: number }>
  monthly: Array<{ month: string; revenue: number }>
}

export interface ServicePopularity {
  period_days: number
  total_services_ordered: number
  services: Array<{
    service_id: string
    name: string
    category: string
    total_orders: number
    completed_orders: number
    cancelled_orders: number
    conversion_rate: number
    total_revenue: number
  }>
  by_category: Array<{
    category: string
    orders: number
    revenue: number
  }>
}

export interface PeakHoursAnalysis {
  period_days: number
  total_orders: number
  by_hour: Array<{
    hour: number
    hour_label: string
    orders: number
    revenue: number
  }>
  by_day: Array<{
    day: number
    day_name: string
    orders: number
    revenue: number
  }>
  heatmap: Array<{
    day: number
    day_name: string
    hour: number
    orders: number
  }>
  peak_hour: string
  peak_day: string
  insights: {
    busiest_hour: string
    busiest_day: string
  }
}

export interface CustomerRetention {
  period_days: number
  total_customers: number
  returning_customers: number
  one_time_customers: number
  return_rate: number
  average_lifetime_value: number
  average_orders_per_customer: number
  churn_rate_30d: number
  active_customers_30d: number
  segments: {
    one_time: number
    occasional: number
    regular: number
    vip: number
  }
  cohorts: Array<{
    cohort: string
    new_customers: number
    returned: number
    retention_rate: number
  }>
}

export const analyticsApi = {
  getSummary: () =>
    api.get<AnalyticsSummary>('/analytics/summary'),
  getRevenue: (days: number = 30) =>
    api.get<RevenueAnalytics>('/analytics/revenue', { params: { days } }),
  getServicePopularity: (days: number = 30) =>
    api.get<ServicePopularity>('/analytics/services', { params: { days } }),
  getPeakHours: (days: number = 30) =>
    api.get<PeakHoursAnalysis>('/analytics/peak-hours', { params: { days } }),
  getCustomerRetention: (days: number = 90) =>
    api.get<CustomerRetention>('/analytics/retention', { params: { days } }),
}

// ==================== OPERATIONS ====================

// Shift types
export interface BoosterShift {
  id: string
  booster_id: string
  booster_name: string | null
  start_time: string
  end_time: string
  status: 'available' | 'booked' | 'completed' | 'cancelled'
  specialties: string[]
  max_orders: number
  orders_taken: number
  notes: string | null
}

// Dispute types
export interface Dispute {
  id: string
  order_id: string
  order_number: string | null
  customer_id: string
  customer_name: string | null
  booster_id: string | null
  booster_name: string | null
  category: string
  subject: string
  status: string
  priority: number
  assigned_to: string | null
  assigned_name: string | null
  resolution_type: string | null
  created_at: string
  resolved_at: string | null
  evidence_count: number
  message_count: number
}

export interface DisputeStats {
  total: number
  open: number
  resolved: number
  resolution_rate: number
  by_category: Record<string, number>
}

// Capacity types
export interface ServiceCapacity {
  has_limits: boolean
  max_daily_orders: number | null
  max_weekly_orders: number | null
  max_concurrent_orders: number | null
  current_daily: number
  current_weekly: number
  current_concurrent: number
}

// SLA types
export interface SLAConfig {
  id: string
  service_id: string | null
  category: string | null
  is_global: boolean
  max_assignment_time: number
  max_start_time: number
  max_completion_time: number | null
  warning_threshold: number
  critical_threshold: number
  auto_reassign_on_breach: boolean
  notify_admin_on_warning: boolean
  notify_admin_on_breach: boolean
}

export interface SLABreach {
  id: string
  order_id: string
  order_number: string | null
  breach_type: string
  status: string
  expected_by: string
  actual_time: string | null
  time_over_minutes: number | null
  admin_notified: boolean
  created_at: string
}

export interface SLAStats {
  period_days: number
  total_orders: number
  total_breaches: number
  breach_rate: number
  by_type: Record<string, number>
}

export interface AutoAssignConfig {
  is_enabled: boolean
  weights: {
    specialty: number
    rating: number
    workload: number
    availability: number
    response_time: number
  }
  min_rating: number
  max_concurrent_orders: number
  fallback_to_roll: boolean
  updated_at: string | null
}

export interface BoosterRecommendation {
  booster_id: string
  booster_name: string
  booster_avatar: string | null
  score: number
  rating: number | null
  total_orders: number
  current_orders: number
  max_concurrent: number
  is_on_shift: boolean
  has_specialty: boolean
  specialties: string[]
  at_capacity: boolean
  below_min_rating: boolean
  is_eligible: boolean
  flags: {
    recommended: boolean
    top_choice: boolean
    capacity_warning: boolean
  }
}

export interface BoosterRecommendationsResponse {
  order_id: string
  order_number: string
  service_name: string | null
  service_category: string | null
  recommendations: BoosterRecommendation[]
  total_available: number
}

export const operationsApi = {
  // Shifts
  getShifts: (params?: { booster_id?: string; start_date?: string; end_date?: string; status?: string }) =>
    api.get<{ shifts: BoosterShift[] }>('/operations/shifts', { params }),
  getMyShifts: (params?: { start_date?: string; end_date?: string }) =>
    api.get<{ shifts: BoosterShift[] }>('/operations/shifts/my', { params }),
  createShift: (data: { start_time: string; end_time: string; specialties?: string[]; max_orders?: number; notes?: string }, boosterId?: string) =>
    api.post('/operations/shifts', data, { params: boosterId ? { booster_id: boosterId } : undefined }),
  updateShift: (shiftId: string, data: Partial<{ start_time: string; end_time: string; status: string; specialties: string[]; max_orders: number; notes: string }>) =>
    api.patch(`/operations/shifts/${shiftId}`, data),
  deleteShift: (shiftId: string) =>
    api.delete(`/operations/shifts/${shiftId}`),
  getAvailableBoosters: (startTime: string, specialty?: string) =>
    api.get('/operations/shifts/available', { params: { start_time: startTime, specialty } }),

  // Booster Recommendation Algorithm
  getAutoAssignConfig: () =>
    api.get<AutoAssignConfig>('/operations/auto-assign/config'),
  updateAutoAssignConfig: (data: Partial<{ is_enabled: boolean; weight_specialty: number; weight_rating: number; weight_workload: number; weight_availability: number; weight_response_time: number; min_rating: number; max_concurrent_orders: number; fallback_to_roll: boolean }>) =>
    api.patch('/operations/auto-assign/config', data),
  getBoosterRecommendations: (orderId: string, limit?: number) =>
    api.get<BoosterRecommendationsResponse>(`/operations/booster-recommendations/${orderId}`, { params: { limit } }),

  // Disputes
  getDisputes: (params?: { status?: string; category?: string; assigned_to?: string; limit?: number }) =>
    api.get<{ disputes: Dispute[] }>('/operations/disputes', { params }),
  getMyDisputes: (status?: string) =>
    api.get<{ disputes: Dispute[] }>('/operations/disputes/my', { params: { status } }),
  getDispute: (disputeId: string) =>
    api.get(`/operations/disputes/${disputeId}`),
  getDisputeStats: () =>
    api.get<DisputeStats>('/operations/disputes/stats'),
  createDispute: (data: { order_id: string; category: string; subject: string; description: string; priority?: number }) =>
    api.post('/operations/disputes', data),
  updateDisputeStatus: (disputeId: string, data: { status: string; assigned_to?: string }) =>
    api.patch(`/operations/disputes/${disputeId}/status`, data),
  resolveDispute: (disputeId: string, data: { resolution_type: string; resolution_notes: string; refund_amount?: number }) =>
    api.post(`/operations/disputes/${disputeId}/resolve`, data),
  addDisputeMessage: (disputeId: string, data: { message: string; is_internal?: boolean }) =>
    api.post(`/operations/disputes/${disputeId}/messages`, data),
  uploadDisputeEvidence: (disputeId: string, file: File, description?: string) => {
    const formData = new FormData()
    formData.append('file', file)
    if (description) formData.append('description', description)
    return api.post(`/operations/disputes/${disputeId}/evidence`, formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    })
  },

  // Capacity
  getServiceCapacity: (serviceId: string) =>
    api.get<ServiceCapacity>(`/operations/capacity/service/${serviceId}`),
  setServiceCapacity: (serviceId: string, data: { max_daily_orders?: number; max_weekly_orders?: number; max_concurrent_orders?: number }) =>
    api.put(`/operations/capacity/service/${serviceId}`, data),
  checkServiceCapacity: (serviceId: string) =>
    api.get(`/operations/capacity/service/${serviceId}/check`),
  getBoosterCapacity: (boosterId: string) =>
    api.get(`/operations/capacity/booster/${boosterId}`),
  setBoosterCapacity: (boosterId: string, data: { max_concurrent_orders: number; max_daily_orders?: number }) =>
    api.put(`/operations/capacity/booster/${boosterId}`, data),

  // SLA
  getSLAConfigs: () =>
    api.get<{ configs: SLAConfig[] }>('/operations/sla/config'),
  createSLAConfig: (data: { service_id?: string; category?: string; max_assignment_time: number; max_start_time: number; max_completion_time?: number; warning_threshold?: number; critical_threshold?: number; auto_reassign_on_breach?: boolean; notify_admin_on_warning?: boolean; notify_admin_on_breach?: boolean }) =>
    api.post('/operations/sla/config', data),
  updateSLAConfig: (configId: string, data: { max_assignment_time?: number; max_start_time?: number; max_completion_time?: number; warning_threshold?: number; critical_threshold?: number; auto_reassign_on_breach?: boolean; notify_admin_on_warning?: boolean; notify_admin_on_breach?: boolean }) =>
    api.put(`/operations/sla/config/${configId}`, data),
  deleteSLAConfig: (configId: string) =>
    api.delete(`/operations/sla/config/${configId}`),
  checkOrderSLA: (orderId: string) =>
    api.get(`/operations/sla/check/${orderId}`),
  getSLABreaches: (params?: { status?: string; limit?: number }) =>
    api.get<{ breaches: SLABreach[] }>('/operations/sla/breaches', { params }),
  getSLAStats: (days?: number) =>
    api.get<SLAStats>('/operations/sla/stats', { params: { days } }),
}

// Advertiser API
export interface AdvertiserOrder {
  id: string
  order_number: string
  service_name: string | null
  customer_name: string
  booster_name: string | null
  status: string
  total_gold: number
  gold_paid: number
  advertiser_cut: number
  character_name: string
  character_realm: string
  region: string
  faction: string
  created_at: string
  completed_at: string | null
}

export interface AdvertiserEarnings {
  total_orders: number
  completed_orders: number
  total_gold_generated: number
  total_earnings: number
  pending_earnings: number
  paid_out: number
  unpaid: number
}

export interface AdvertiserPayment {
  id: string
  amount: number
  status: string
  admin_name: string
  created_at: string
  sent_at: string | null
  confirmed_at: string | null
  expires_at: string
  is_expired: boolean
}

export interface CreateAdvertiserOrderData {
  customer_discord_id: string
  service_id?: string
  service_name?: string
  character_name: string
  character_realm: string
  character_class?: string
  faction: 'alliance' | 'horde'
  region: 'eu' | 'us' | 'kr' | 'tw'
  total_gold: number
  notes?: string
}

export const advertiserApi = {
  // Orders
  getMyOrders: (params?: { status?: string; page?: number; page_size?: number }) =>
    api.get<{ orders: AdvertiserOrder[]; total: number; page: number; page_size: number }>('/advertiser/orders', { params }),
  getEarnings: () =>
    api.get<AdvertiserEarnings>('/advertiser/earnings'),
  createOrder: (data: CreateAdvertiserOrderData) =>
    api.post<{ id: string; order_number: string; status: string; total_gold: number; message: string }>('/advertiser/orders', data),
}

export const advertiserPaymentsApi = {
  // Advertiser endpoints
  getMyPayments: () =>
    api.get<{ pending: AdvertiserPayment[]; confirmed: AdvertiserPayment[]; total_earned: number }>('/advertiser-payments/my-payments'),
  confirm: (paymentCode: string) =>
    api.post('/advertiser-payments/confirm', { payment_code: paymentCode }),

  // Admin endpoints
  initiate: (data: { advertiser_id: string; amount: number; notes?: string; order_ids?: string[] }) =>
    api.post('/advertiser-payments/initiate', data),
  markSent: (paymentId: string) =>
    api.post(`/advertiser-payments/${paymentId}/mark-sent`),
  getCode: (paymentId: string) =>
    api.get<{ payment_code: string; expires_at: string }>(`/advertiser-payments/${paymentId}/code`),
  cancel: (paymentId: string) =>
    api.post(`/advertiser-payments/${paymentId}/cancel`),
  list: (params?: { status?: string; advertiser_id?: string; page?: number; page_size?: number }) =>
    api.get('/advertiser-payments', { params }),
}
