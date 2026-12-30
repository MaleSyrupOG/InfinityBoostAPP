import { api } from './client'
import { everyPage } from '../../utils/everyPage'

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
  can_reapply: boolean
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

export const boosterApplicationsApi = {
  submit: (data: CreateBoosterApplication) =>
    api.post<BoosterApplication>('/booster-applications', data),
  checkStatus: (discordId: string) =>
    api.get<BoosterApplicationStatusCheck>(`/booster-applications/check/${discordId}`),
  // Admin endpoints
  /** All of them: the page searches here. */
  list: (status?: string) =>
    everyPage(100, (page) => api.get<BoosterApplication[]>('/admin/booster-applications', { params: { status, page, page_size: 100 } }).then(({ data }) => ({ rows: data }))),
  getStats: () =>
    api.get<BoosterApplicationStats>('/admin/booster-applications/stats'),
  get: (id: string) =>
    api.get<BoosterApplication>(`/admin/booster-applications/${id}`),
  review: (id: string, data: BoosterApplicationReview) =>
    api.patch<BoosterApplication>(`/admin/booster-applications/${id}/review`, data),
  delete: (id: string) =>
    api.delete(`/admin/booster-applications/${id}`),
}

// Advertiser Applications
export interface CreateAdvertiserApplication {
  discord_id: string
  discord_username: string
  character_name: string
  character_realm: string
  region: string
  experience_level: string
  previous_communities?: string
  languages: string[]
  availability: string
  why_join: string
}

export interface AdvertiserApplication {
  id: string
  discord_id: string
  discord_username: string
  discord_message_id: string | null
  character_name: string
  character_realm: string
  region: string
  experience_level: string
  previous_communities: string | null
  languages: string[]
  availability: string
  why_join: string
  status: 'pending' | 'reviewing' | 'approved' | 'rejected'
  reviewed_by: string | null
  reviewed_at: string | null
  admin_notes: string | null
  created_at: string
  updated_at: string
}

export interface AdvertiserApplicationStatusCheck {
  has_applied: boolean
  status: 'pending' | 'reviewing' | 'approved' | 'rejected' | null
  applied_at: string | null
  can_reapply: boolean
}

export interface AdvertiserApplicationReview {
  approved: boolean
  admin_notes?: string
}

export interface AdvertiserApplicationStats {
  pending: number
  reviewing: number
  approved: number
  rejected: number
  total: number
}

export const advertiserApplicationsApi = {
  submit: (data: CreateAdvertiserApplication) =>
    api.post<AdvertiserApplication>('/advertiser-applications', data),
  checkStatus: (discordId: string) =>
    api.get<AdvertiserApplicationStatusCheck>(`/advertiser-applications/check/${discordId}`),
  // Admin endpoints
  /** All of them: the page searches here. */
  list: (status?: string) =>
    everyPage(100, (page) => api.get<AdvertiserApplication[]>('/admin/advertiser-applications', { params: { status, page, page_size: 100 } }).then(({ data }) => ({ rows: data }))),
  getStats: () =>
    api.get<AdvertiserApplicationStats>('/admin/advertiser-applications/stats'),
  get: (id: string) =>
    api.get<AdvertiserApplication>(`/admin/advertiser-applications/${id}`),
  review: (id: string, data: AdvertiserApplicationReview) =>
    api.patch<AdvertiserApplication>(`/admin/advertiser-applications/${id}/review`, data),
  delete: (id: string) =>
    api.delete(`/admin/advertiser-applications/${id}`),
}
