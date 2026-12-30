import { api } from './client'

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
  /** What its services cost there one by one. Null: it is not known, or the bundle saves nothing. */
  regular_price?: number | null
  price_eu: number
  price_us: number
  price_kr: number
  price_tw: number
  is_active: boolean
  starts_at: string | null
  ends_at: string | null
  max_purchases: number | null
  times_purchased: number
  is_available: boolean
  game_id: string | null
  /** The largest team among its services does the whole bundle. */
  required_boosters: number
  role_template: Record<string, number> | null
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
  max_uses: number | null
  times_used: number
  show_on_homepage: boolean
  homepage_priority: number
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

export interface AffiliateReferral {
  id: string
  customer_name: string
  created_at: string | null
  has_purchased: boolean
  total_purchases: number
  total_gold_spent: number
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
  getBundles: (region: string = 'eu', game_id?: string) =>
    api.get<{ bundles: Bundle[] }>('/marketing/bundles', { params: { region, game_id } }),
  getBundle: (id: string, region: string = 'eu') =>
    api.get<Bundle>(`/marketing/bundles/${id}`, { params: { region } }),
  createBundle: (data: {
    name: string
    description: string
    discount_type: string
    discount_value: number
    service_items: Array<{ service_id: string; quantity?: number; preset_options?: Record<string, unknown> | null }>
    price_eu: number
    price_us: number
    price_kr?: number
    price_tw?: number
    image_url?: string
    starts_at?: string | null
    ends_at?: string | null
    max_purchases?: number
    game_id?: string | null
  }) => api.post('/marketing/bundles', data),
  getAllBundles: () =>
    api.get<{ bundles: Bundle[] }>('/marketing/bundles/all'),
  updateBundle: (id: string, data: {
    name?: string
    description?: string
    discount_type?: string
    discount_value?: number
    service_items?: Array<{ service_id: string; quantity?: number; preset_options?: Record<string, unknown> | null }>
    price_eu?: number
    price_us?: number
    price_kr?: number
    price_tw?: number
    image_url?: string
    is_active?: boolean
    starts_at?: string | null
    ends_at?: string | null
    max_purchases?: number | null
    game_id?: string | null
  }) => api.put(`/marketing/bundles/${id}`, data),
  deleteBundle: (id: string) =>
    api.delete(`/marketing/bundles/${id}`),
  uploadBundleImage: (id: string, file: File) => {
    const formData = new FormData()
    formData.append('file', file)
    return api.post(`/marketing/bundles/${id}/image`, formData)
  },
  deleteBundleImage: (id: string) =>
    api.delete(`/marketing/bundles/${id}/image`),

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
  getAllFlashSales: () =>
    api.get<{ flash_sales: FlashSale[] }>('/marketing/flash-sales/all'),
  updateFlashSale: (id: string, data: {
    name?: string
    description?: string | null
    banner_image_url?: string | null
    discount_type?: string
    discount_value?: number
    applies_to?: string
    category?: string
    service_ids?: string[]
    starts_at?: string
    ends_at?: string
    is_active?: boolean
    max_uses?: number
    show_on_homepage?: boolean
    homepage_priority?: number
  }) => api.put(`/marketing/flash-sales/${id}`, data),
  deleteFlashSale: (id: string) =>
    api.delete(`/marketing/flash-sales/${id}`),

  // Affiliates
  getAffiliateTiers: () =>
    api.get<{ tiers: AffiliateTier[] }>('/marketing/affiliate/tiers'),
  getMyAffiliate: () =>
    api.get<{ enrolled: boolean; affiliate?: AffiliateProfile; recent_earnings?: AffiliateEarning[]; referrals?: AffiliateReferral[]; pending_earnings?: number; confirmed_earnings?: number; conversion_rate?: number }>('/marketing/affiliate/me'),
  getAffiliateBalance: () =>
    api.get<{ has_balance: boolean; balance: number }>('/marketing/affiliate/balance'),
  enrollAsAffiliate: (data?: { website_url?: string; social_media?: Record<string, string> }) =>
    api.post<{ id: string; referral_code: string }>('/marketing/affiliate/enroll', data || {}),
  setCustomCode: (code: string) =>
    api.post<{ message: string; code: string }>('/marketing/affiliate/custom-code', { code }),
  trackReferral: (code: string, source?: string) =>
    api.post('/marketing/affiliate/track-referral', { code, source }),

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
