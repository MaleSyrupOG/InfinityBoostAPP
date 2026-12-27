import { api } from './client'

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
  commission_rate: number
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
  current_tier: string
  current_rate: number
  current_rate_display: string
  next_tier_threshold: number | null
  gold_to_next_tier: number | null
  progress_percentage: number
}

export interface CreateAdvertiserOrderData {
  customer_discord_id: string
  service_id?: string
  service_name?: string
  bundle_id?: string
  character_name: string
  character_realm: string
  character_class?: string
  faction: 'alliance' | 'horde'
  region: 'eu' | 'us' | 'kr' | 'tw'
  total_gold: number
  notes?: string
}

export interface CommissionEntry {
  order_id: string
  order_number: string
  service_name: string | null
  order_gold: number
  commission_rate_bp: number
  commission_rate_display: string
  commission_gold: number
  status: string
  created_at: string
  completed_at: string | null
}

export interface PipelineSection {
  count: number
  total_commission_gold: number
  entries: CommissionEntry[]
}

export interface CommissionPipelineResponse {
  pending: PipelineSection
  confirmed: PipelineSection
  paid: PipelineSection
  current_tier: string
  current_rate_display: string
}

export interface TierBenefitInfo {
  tier: string
  display_name: string
  commission_rate_display: string
  color: string
  is_current: boolean
  is_next: boolean
}

export interface TierProgressResponse {
  current_tier: string
  current_tier_display: string
  current_rate_bp: number
  current_rate_display: string
  current_color: string
  orders_30d: number
  completion_rate: number
  completion_rate_display: string
  next_tier: string | null
  next_tier_display: string | null
  next_tier_orders_required: number | null
  next_tier_completion_required: number | null
  orders_progress_pct: number
  completion_progress_pct: number
  grace_period_active: boolean
  grace_period_message: string | null
  tier_benefits: TierBenefitInfo[]
}

export interface TierHistoryItem {
  id: string
  old_tier: string
  new_tier: string
  trigger: string
  reason: string | null
  created_at: string
}

export interface TierHistoryPage {
  items: TierHistoryItem[]
  total_count: number
  page: number
  page_size: number
}

export const advertiserApi = {
  // Orders
  getMyOrders: (params?: { status?: string; page?: number; page_size?: number }) =>
    api.get<{ orders: AdvertiserOrder[]; total: number; page: number; page_size: number }>('/advertiser/orders', { params }),
  getEarnings: () =>
    api.get<AdvertiserEarnings>('/advertiser/earnings'),
  createOrder: (data: CreateAdvertiserOrderData) =>
    api.post<{ id: string; order_number: string; status: string; total_gold: number; message: string }>('/advertiser/orders', data),
  getCommissionPipeline: () =>
    api.get<CommissionPipelineResponse>('/advertiser/commission-pipeline'),
  getTierProgress: () =>
    api.get<TierProgressResponse>('/advertiser/tier'),
  getTierHistory: (page?: number) =>
    api.get<TierHistoryPage>('/advertiser/tier/history', { params: { page } }),
}
