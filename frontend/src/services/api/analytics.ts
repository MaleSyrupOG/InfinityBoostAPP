import { api } from './client'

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

export interface OrderVolumeAnalytics {
  period_days: number
  total_orders: number
  completed_orders: number
  cancelled_orders: number
  in_progress_orders: number
  /** Of the orders that ended. Null: none has. It is the one of /admin summary. */
  completion_rate: number | null
  cancellation_rate: number
  /** Null, as the next one: there was nothing before to compare it with. */
  orders_change_percent: number | null
  completion_rate_change: number | null
  daily: Array<{ date: string; total: number; completed: number; cancelled: number }>
}

export interface RevenueAnalytics {
  period_days: number
  total_revenue: number
  total_orders: number
  average_order_value: number
  /** Null: there was nothing before to compare it with. */
  revenue_change_percent: number | null
  daily: Array<{ date: string; revenue: number }>
  weekly: Array<{ week: string; revenue: number }>
  monthly: Array<{ month: string; revenue: number }>
}

/** Of the orders that ended in these days, which are the ones of the revenue. */
export interface ServicePopularity {
  period_days: number
  services: Array<{
    service_id: string
    name: string
    category: string
    completed_orders: number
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
  /** Null, as the next one: there are no orders. */
  peak_hour: string | null
  peak_day: string | null
}

/** Who completed an order, since the first one. An order that was cancelled is not there for anything. */
export interface Customers {
  customers: number
  average_gold: number
  average_orders: number
  /** Null: nobody has two. */
  average_days_between: number | null
  /** The tier that each one reads on their page. */
  tiers: Array<{ tier: string; name: string; customers: number }>
  /** The last six, by the month of their first order. The percentage is null if they are too few for one. */
  months: Array<{ month: string; customers: number; came_back: number; percent: number | null }>
  /** The first fifty. */
  top_customers: TopCustomer[]
}

export interface TopCustomer {
  id: string
  name: string
  tier: string
  tier_name: string
  total_gold_spent: number
  order_count: number
  avg_order_value: number
  first_order: string
  last_order: string
}

export interface AdvertiserAnalytics {
  period_days: number
  summary: {
    total_sourced_orders: number
    completed_orders: number
    conversion_rate: number
    total_commission_gold: number
    avg_commission_per_order: number
  }
  advertisers: AdvertiserEntry[]
  tier_summary: TierSummaryEntry[]
}

export interface AdvertiserEntry {
  id: string
  name: string
  tier: string
  orders_sourced: number
  completed: number
  conversion_rate: number
  total_commission: number
  avg_order_value: number
}

export interface TierSummaryEntry {
  tier: string
  count: number
  orders: number
  commission: number
  rate_display: string
}

export interface BoosterPerformanceEntry {
  id: string
  name: string
  avatar: string | null
  total_completed: number
  average_rating: number | null
  avg_response_minutes: number | null
  acceptance_rate: number | null
  active_orders: number
  specialties: string[]
  is_available: boolean
}

export interface BoosterTrendPoint {
  period: string
  completions: number
  avg_rating: number | null
  avg_response_minutes: number | null
  earnings: number
}

export interface BoosterTrendsResponse {
  data: BoosterTrendPoint[]
  start_date: string
  end_date: string
  granularity: string
}

export const analyticsApi = {
  getSummary: () =>
    api.get<AnalyticsSummary>('/analytics/summary'),
  // The hours, the days and the months of these are the ones of `time_zone`
  getOrderVolume: (days: number, time_zone: string) =>
    api.get<OrderVolumeAnalytics>('/analytics/orders', { params: { days, time_zone } }),
  getRevenue: (days: number, time_zone: string) =>
    api.get<RevenueAnalytics>('/analytics/revenue', { params: { days, time_zone } }),
  getPeakHours: (days: number, time_zone: string) =>
    api.get<PeakHoursAnalysis>('/analytics/peak-hours', { params: { days, time_zone } }),
  getCustomers: (time_zone: string) =>
    api.get<Customers>('/analytics/customers', { params: { time_zone } }),
  getServicePopularity: (days: number = 30) =>
    api.get<ServicePopularity>('/analytics/services', { params: { days } }),
  getAdvertiserAnalytics: (days: number = 30) =>
    api.get<AdvertiserAnalytics>('/analytics/advertiser-performance', { params: { days } }),
  getBoosterPerformance: () =>
    api.get<BoosterPerformanceEntry[]>('/analytics/booster-performance'),
  getBoosterTrends: (boosterId: string, params?: { start_date?: string; end_date?: string; granularity?: string; time_zone?: string }) =>
    api.get<BoosterTrendsResponse>(`/analytics/booster-performance/${boosterId}/trends`, { params }),
}
