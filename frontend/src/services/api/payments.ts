import { api } from './client'

// Revalidate even when the browser still holds a response from an older server.
const historyHeaders = { 'Cache-Control': 'no-cache' }

/** A payout for whoever gets it. */
export interface MyPayout {
  id: string
  amount: number
  status: string
  admin_name: string
  created_at: string
  sent_at: string | null
  confirmed_at: string | null
  expires_at: string
  is_expired: boolean
  /** Only the history of a booster has it, of the ones that they confirmed. */
  payment_code?: string | null
}

export interface AdvertiserPayment extends MyPayout {
  /** "kept": what they took of an order that they collected. "paid_back": what they gave back, and its amount is below 0. */
  kind?: 'payout' | 'kept' | 'paid_back'
  /** The order whose commission it is, if they kept it or paid it back before the order ended. */
  kept_order_number?: string | null
  kept_order_cancelled?: boolean
}

/** What a payout pays, and what opens it: an order, or the raid run of some seats. `confirmed_its_gold`: whoever gets it said that it was paid. */
export interface PaidOrder { order_number: string; order_id: string | null; run_number: number | null; confirmed_its_gold?: boolean }

export interface AdminPayout {
  id: string
  booster_id: string
  booster_name: string
  admin_id: string
  admin_name: string
  amount: number
  status: string
  created_at: string
  sent_at: string | null
  confirmed_at: string | null
  expires_at: string
  order_numbers: string[]
  orders: PaidOrder[]
  /** What the booster says that they got, when it is not this amount. */
  wrong_amount?: string | null
}

export interface PayoutQueueItem {
  booster_id: string
  booster_name: string
  booster_discord_id: string
  total_unpaid_gold: number
  order_count: number
  /** What is paid at once: an order, or a raid run with all of its seats, which is called "RUN-12 (8 seats)". */
  unpaid_orders: { order_ids: string[]; order_number: string; run_number: number | null; payout_amount: number; completed_at: string | null; confirmed_its_gold?: boolean }[]
  /** Why whoever pays them has to look at their account first. */
  problem?: string | null
}

export interface BulkInitiateResult {
  booster_id: string
  booster_name: string | null
  success: boolean
  payment_id: string | null
  payment_code: string | null
  error: string | null
}

export const boosterPaymentsApi = {
  // Admin endpoints
  initiate: (data: { booster_id: string; amount: number; notes?: string; order_ids: string[] }) =>
    api.post('/booster-payments/initiate', data),
  markSent: (paymentId: string) =>
    api.post(`/booster-payments/${paymentId}/mark-sent`),
  getCode: (paymentId: string) =>
    api.get(`/booster-payments/${paymentId}/code`),
  cancel: (paymentId: string) =>
    api.post(`/booster-payments/${paymentId}/cancel`),
  list: (params?: { status?: string; booster_id?: string; page?: number; page_size?: number }) =>
    api.get('/booster-payments', { params, headers: historyHeaders }),
  getPayoutQueue: () =>
    api.get<{ queue: PayoutQueueItem[]; active_payments: AdminPayout[] }>('/booster-payments/queue'),
  renewCode: (paymentId: string) =>
    api.post<{ payment_code: string }>(`/booster-payments/${paymentId}/renew-code`),
  initiateBulk: (items: { booster_id: string; amount: number; notes?: string; order_ids: string[] }[]) =>
    api.post<{ results: BulkInitiateResult[] }>('/booster-payments/initiate-bulk', { items }),

  // Booster endpoints
  getMyPayments: () => api.get<{ pending: MyPayout[]; confirmed: MyPayout[]; total_earned: number }>('/booster-payments/my-payments'),
  getMyHistory: (params?: { page?: number; page_size?: number; search?: string; from_date?: string; to_date?: string }) =>
    api.get<{ payments: MyPayout[]; total: number }>('/booster-payments/my-history', { params }),
  confirm: (paymentCode: string) =>
    api.post<{ amount: number }>('/booster-payments/confirm', { payment_code: paymentCode }),
  flagAmount: (paymentId: string, reason: string) =>
    api.post(`/booster-payments/${paymentId}/flag-amount`, { reason }),
}

export interface AdvertiserBulkInitiateResult {
  advertiser_id: string
  advertiser_name: string | null
  success: boolean
  payment_id: string | null
  payment_code: string | null
  error: string | null
}

/** A payout of an advertiser for the admins. */
export interface AdvertiserPayout {
  id: string
  advertiser_id: string
  advertiser_name: string
  admin_id: string
  admin_name: string
  amount: number
  status: string
  created_at: string
  sent_at: string | null
  confirmed_at: string | null
  kind?: 'payout' | 'kept' | 'paid_back'
  kept_order_number?: string | null
  kept_order_id?: string | null
}

export const advertiserPaymentsApi = {
  // Advertiser endpoints
  getMyPayments: () =>
    api.get<{ pending: AdvertiserPayment[]; confirmed: AdvertiserPayment[]; total_earned: number }>('/advertiser-payments/my-payments'),
  confirm: (paymentCode: string) =>
    api.post<{ amount: number }>('/advertiser-payments/confirm', { payment_code: paymentCode }),

  // Admin endpoints
  initiate: (data: { advertiser_id: string; amount: number; notes?: string; order_ids?: string[] }) =>
    api.post('/advertiser-payments/initiate', data),
  markSent: (paymentId: string) =>
    api.post(`/advertiser-payments/${paymentId}/mark-sent`),
  getCode: (paymentId: string) =>
    api.get<{ payment_code: string; expires_at: string }>(`/advertiser-payments/${paymentId}/code`),
  /** `neverArrived`: its gold is marked as sent, and the admin says that it is not there. */
  cancel: (paymentId: string, neverArrived: boolean) =>
    api.post(`/advertiser-payments/${paymentId}/cancel`, { never_arrived: neverArrived }),
  list: (params?: { status?: string; advertiser_id?: string; page?: number; page_size?: number }) =>
    api.get<{ payments: AdvertiserPayout[]; total: number }>('/advertiser-payments', { params, headers: historyHeaders }),
  /** The ones that are not over, all of them. */
  listOpen: () =>
    api.get<{ payments: AdvertiserPayout[]; total: number }>('/advertiser-payments/open', { headers: historyHeaders }),
  renewCode: (paymentId: string) =>
    api.post<{ payment_code: string }>(`/advertiser-payments/${paymentId}/renew-code`),
  /** `had`: all that they had had when the admin looked at them. */
  writeDownPaidBack: (data: { advertiser_id: string; amount: number; had: number }) =>
    api.post<{ amount: number; owes: number; unpaid: number }>('/advertiser-payments/paid-back', data),
  initiateBulk: (items: { advertiser_id: string; amount: number; notes?: string; order_ids?: string[] }[]) =>
    api.post<{ results: AdvertiserBulkInitiateResult[] }>('/advertiser-payments/initiate-bulk', { items }),
}
