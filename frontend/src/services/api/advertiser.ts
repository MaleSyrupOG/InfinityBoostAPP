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
  next_tier_threshold: number | null
  gold_to_next_tier: number | null
  progress_percentage: number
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
}
