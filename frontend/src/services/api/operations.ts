import { api } from './client'
import { everyPage } from '../../utils/everyPage'
import type { GameRole } from '../../utils/wow-constants'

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
export interface DisputeTeamMember {
  booster_id: string
  name: string
  /** What they play. Null for a leader from before the roll asked for it. */
  plays: GameRole | null
  state: 'leader' | 'member' | 'former'
}

export interface Dispute {
  id: string
  order_id: string
  order_number: string | null
  customer_id: string
  customer_name: string | null
  booster_id: string | null
  booster_name: string | null
  /** Null if the order is for one booster. */
  team: DisputeTeamMember[] | null
  /** It is about a seat of a raid run: what is decided goes back, now or when an admin closes the run. `price` is gold and balance. */
  run?: { name: string; is_closed: boolean; price: number } | null
  /** While it is not solved: what a full refund gives back, less what went back or was decided already. The gold of a cancelled order goes back
   *  with a receipt, and the API refuses a refund of it that is written by hand. */
  gives_back?: { gold: number; balance: number; is_cancelled: boolean } | null
  /** The order is of the admin who looks at it, so another one decides what gold it gives back. */
  is_own?: boolean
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

export interface DisputeEvidenceFile {
  id: string
  /** It opens the file for some minutes: the dispute is read again to get another. */
  file_url: string
  file_type: string
  description: string | null
  uploaded_by: string
  uploaded_at: string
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

// Batch SLA dashboard types
export interface SLAActiveOrder {
  order_id: string
  order_number: string
  service_name: string | null
  status: string
  booster_name: string | null
  sla_status: 'ok' | 'warning' | 'critical' | 'breached' | 'no_sla'
  completion_source: 'sla_config' | 'service_estimate' | null
  breaches: Array<{
    type: string
    status: string
    expected_by: string
    percentage?: number
    minutes_over?: number
  }>
  config: {
    max_assignment_time: number | null
    max_start_time: number | null
    max_completion_time: number | null
  } | null
}

export interface SLAActiveResponse {
  total: number
  /** Of all of them, and not only of the ones that come. */
  by_status: Partial<Record<SLAActiveOrder['sla_status'], number>>
  limit: number
  offset: number
  orders: SLAActiveOrder[]
}

export interface BoosterRecommendation {
  booster_id: string
  booster_name: string
  booster_avatar: string | null
  /** The sum of the points, out of 100. */
  score: number
  /** What each thing gave, by the key of its factor. */
  points: Record<string, number>
  /** The factors that nobody knows yet of them: they give half of their points. */
  unknown: string[]
  rating: number | null
  total_orders: number
  current_orders: number
  max_concurrent: number
  has_specialty: boolean
  at_capacity: boolean
  below_min_rating: boolean
  is_eligible: boolean
  flags: {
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

/** How the boosters are ranked, and who would be first for an order of one kind. */
export interface BoosterRanking {
  factors: { key: string; name: string; points: number; about: string }[]
  about_unknown: string
  /** Who has less, or that many orders already, is not recommended. */
  min_rating: number
  max_orders: number
  recommendations: BoosterRecommendation[]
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
  getBoosterRanking: (category: string) =>
    api.get<BoosterRanking>('/operations/booster-recommendations', { params: { category } }),
  getBoosterRecommendations: (orderId: string, limit?: number) =>
    api.get<BoosterRecommendationsResponse>(`/operations/booster-recommendations/${orderId}`, { params: { limit } }),

  // Disputes
  /** `total`: how many there are, also the ones that the limit leaves out. */
  getDisputes: (params?: { status?: string; category?: string; assigned_to?: string; limit?: number }) =>
    api.get<{ disputes: Dispute[]; total: number }>('/operations/disputes', { params }),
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
    return api.post(`/operations/disputes/${disputeId}/evidence`, formData)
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
    api.get<{ breaches: SLABreach[]; total: number }>('/operations/sla/breaches', { params }),
  getSLAStats: (days?: number) =>
    api.get<SLAStats>('/operations/sla/stats', { params: { days } }),
  getActiveSLA: (params?: { status_filter?: string; limit?: number; offset?: number }) =>
    api.get<SLAActiveResponse>('/operations/sla/active', { params }),
  /** Of every order that can be late. */
  getEverySLA: () =>
    everyPage(200, (page) => operationsApi.getActiveSLA({ limit: 200, offset: (page - 1) * 200 }).then(({ data }) => ({
      rows: data.orders.map((one) => ({ ...one, id: one.order_id })), total: data.total,
    }))),
}
