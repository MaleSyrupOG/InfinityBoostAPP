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
  completion_rate: number
  cancellation_rate: number
  orders_change_percent: number
  completion_rate_change: number
  daily: Array<{ date: string; total: number; completed: number; cancelled: number }>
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
  getOrderVolume: (days: number = 30) =>
    api.get<OrderVolumeAnalytics>('/analytics/orders', { params: { days } }),
  getRevenue: (days: number = 30) =>
    api.get<RevenueAnalytics>('/analytics/revenue', { params: { days } }),
  getServicePopularity: (days: number = 30) =>
    api.get<ServicePopularity>('/analytics/services', { params: { days } }),
  getPeakHours: (days: number = 30) =>
    api.get<PeakHoursAnalysis>('/analytics/peak-hours', { params: { days } }),
  getCustomerRetention: (days: number = 90) =>
    api.get<CustomerRetention>('/analytics/retention', { params: { days } }),
}
