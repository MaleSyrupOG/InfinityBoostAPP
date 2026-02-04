import { api } from './client'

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
