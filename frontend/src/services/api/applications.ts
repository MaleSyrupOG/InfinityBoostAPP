import { api } from './client'
import { everyPage } from '../../utils/everyPage'

/** What the one form sends: what both ask, and the part of each one that they want to be. */
export interface ApplicationForm {
  character_name: string
  character_realm: string
  region: string
  experience_description: string
  hours_per_week: number
  booster: { specialties: string[]; raiderio_url: string | null; warcraftlogs_url: string | null } | null
  advertiser: { languages: string[]; previous_communities: string | null; why_join: string } | null
}

/** How one of theirs is. `open`: it can be sent. `refused`: the last one was, and it can be sent again. */
export interface ApplicationState {
  state: 'open' | 'waiting' | 'refused' | 'has_role'
  applied_at: string | null
  answered_at: string | null
}
export type ApplicationStates = Record<'booster' | 'advertiser', ApplicationState>

export interface SentApplications {
  booster: BoosterApplication | null
  advertiser: AdvertiserApplication | null
}

export const applicationsApi = {
  /** All of them are saved, or none is. */
  send: (form: ApplicationForm) => api.post<SentApplications>('/applications', form),
  mine: () => api.get<ApplicationStates>('/applications/mine'),
}

/** The last one of the other kind of the same person. */
interface OtherApplication {
  id: string
  status: string
}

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
  status: 'pending' | 'reviewing' | 'approved' | 'rejected'
  reviewed_by: string | null
  reviewed_by_name?: string | null
  reviewed_at: string | null
  admin_notes: string | null
  created_at: string
  updated_at: string
  /** If they asked for both. Only what the staff reads has it. */
  other?: OtherApplication | null
}

export interface BoosterApplicationReview {
  approved: boolean
  admin_notes?: string
}

/** How many wait for an answer. */
export interface BoosterApplicationStats {
  pending: number
}

export const boosterApplicationsApi = {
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
export interface AdvertiserApplication {
  id: string
  discord_id: string
  discord_username: string
  discord_message_id: string | null
  character_name: string
  character_realm: string
  region: string
  experience_description: string
  hours_per_week: number
  languages: string[]
  previous_communities: string | null
  why_join: string
  status: 'pending' | 'reviewing' | 'approved' | 'rejected'
  reviewed_by: string | null
  reviewed_by_name?: string | null
  reviewed_at: string | null
  admin_notes: string | null
  created_at: string
  updated_at: string
  /** If they asked for both. Only what the staff reads has it. */
  other?: OtherApplication | null
}

export interface AdvertiserApplicationReview {
  approved: boolean
  admin_notes?: string
}

/** How many wait for an answer. */
export interface AdvertiserApplicationStats {
  pending: number
}

export const advertiserApplicationsApi = {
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
