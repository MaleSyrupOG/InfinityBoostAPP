import { api } from './client'
import type { HandOverSummary, PayTo } from './orders'

export type CommissionState = 'not_done' | 'waiting' | 'paid'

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
  /** Null: it gives nothing. */
  commission_state: CommissionState | null
  /** What of it they have already. */
  commission_paid: number
  commission_rate: number
  commission_rate_display: string
  character_name: string
  character_realm: string
  region: string
  faction: string
  created_at: string
  completed_at: string | null
  /** They collect its gold, or did. */
  hand_over?: HandOverSummary | null
}

export interface AdvertiserEarnings {
  total_orders: number
  completed_orders: number
  total_gold_generated: number
  /** The gold of the orders of the list, by how the commission of each one is. */
  commissions: Record<CommissionState, number>
  paid_out: number
  unpaid: number
  /** More gold than they earned: then nothing is unpaid. */
  owes?: number
  pay_back_to?: PayTo | null
  to_hand_over?: { gold: number; orders: number }
  /** Their characters, one for each place where they may collect the gold of their customers. */
  collects_in?: PayTo[]
  current_tier: string
  current_rate: number
  current_rate_display: string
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
  /** The price that the page wrote by itself, if they did not write another one: a sale can end while they book. */
  expected_price?: number
  advertiser_collects?: boolean
  notes?: string
  order_id?: string  // see useOrderId
}

export interface TierBenefitInfo {
  tier: string
  display_name: string
  commission_rate_display: string
  how_to_reach: string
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
  /** Null: they have booked nothing in the last 30 days. */
  completion_rate: number | null
  completion_rate_display: string
  next_tier: string | null
  next_tier_display: string | null
  next_tier_orders_required: number | null
  next_tier_completion_required: number | null
  orders_progress_pct: number
  completion_progress_pct: number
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
  getMyOrders: (params?: { status?: string; commission?: string; page?: number; page_size?: number }) =>
    api.get<{ orders: AdvertiserOrder[]; total: number; page: number; page_size: number }>('/advertiser/orders', { params }),
  getEarnings: () =>
    api.get<AdvertiserEarnings>('/advertiser/earnings'),
  createOrder: (data: CreateAdvertiserOrderData) =>
    api.post<{ id: string; order_number: string; status: string; total_gold: number; message: string }>('/advertiser/orders', data),
  getTierProgress: () =>
    api.get<TierProgressResponse>('/advertiser/tier'),
  getTierHistory: (page?: number) =>
    api.get<TierHistoryPage>('/advertiser/tier/history', { params: { page } }),
}
