import { api } from './client'
import type { Region } from '../../types/region'

/** What a run sells: a type of seat, or an item that a customer can pay for on top of their seat. */
export type RaidPriceKind = 'seat' | 'item'

/** A line of the price list of a raid. 0 where it is not sold. */
export interface RaidPrice {
  id: string
  kind: RaidPriceKind
  name: string
  description: string
  price_eu: number
  price_us: number
  price_kr: number
  price_tw: number
  is_active: boolean
}

/** A new one has no id yet. */
export type RaidPriceData = Omit<RaidPrice, 'id'> & { id?: string }

export interface RunRaid {
  id: string
  name: string
  description: string
  image_url: string | null
  estimated_minutes: number | null
}

/** A run as anybody reads it. The times are in UTC, without a zone. */
export interface RaidRun {
  number: number
  name: string
  status: string
  service: RunRaid
  region: Region
  armor: string | null
  start_at: string
  cancel_until: string
  sales_close_at: string
  seats: number
  seats_left: number
  boosters: number
  /** What the button of a seat says. */
  sales: string
  sale: { name: string; ends_at: string } | null
  sells: { id: string; kind: RaidPriceKind; name: string; description: string; price: number; full_price: number; left: number }[]
}

export interface AdminRun extends Omit<RaidRun, 'seats_left' | 'sales' | 'sale' | 'sells'> {
  version: number
  roles: Record<string, number> | null
  leader: { user_id: string; name: string; character_class: string; spec: string; problem: string | null } | null
  leader_extra_bp: number
  boosters_rate_bp: number
  sells: {
    id: string; raid_price_id: string | null; kind: RaidPriceKind; name: string; description: string; price: number
    max_sold: number | null; taken: number
  }[]
  seats_taken: number
  spots_taken: number
  /** Somebody has bought a seat at any time, or a booster signed up: some things do not change since then. */
  bought: boolean
  signed_up: boolean
}

export interface RunData {
  service_id: string
  region: Region
  start_at: string
  cancel_until: string
  sales_close_at: string
  seats: number
  boosters: number
  roles: Record<string, number> | null
  armor: string | null
  leader: { user_id: string; character_class: string; spec: string } | null
  leader_extra_bp: number
  boosters_rate_bp: number
  sells: { id?: string; raid_price_id?: string; price: number; max_sold: number | null }[]
}

/** What there is to choose in the form of a run. */
export interface RunFormData {
  raids: { id: string; name: string; raid_max_players: number; raid_prices: RaidPrice[] }[]
  boosters: { id: string; name: string }[]
  boosters_rate_bp: number
}

export const raidsApi = {
  list: (raidId?: string) => api.get<RaidRun[]>('/raids', { params: { service_id: raidId } }),
  get: (number: string) => api.get<RaidRun>(`/raids/${number}`),
  adminList: (ended: boolean) => api.get<{ runs: AdminRun[] }>('/admin/raids', { params: { ended } }),
  form: () => api.get<RunFormData>('/admin/raids/form'),
  schedule: (data: RunData) => api.post<AdminRun>('/admin/raids', data),
  edit: (run: AdminRun, data: RunData) => api.put<AdminRun>(`/admin/raids/${run.number}`, { ...data, version: run.version }),
  move: (run: AdminRun, start_at: string) => api.post<AdminRun>(`/admin/raids/${run.number}/move`, { start_at, version: run.version }),
  cancel: (run: AdminRun) => api.post<AdminRun>(`/admin/raids/${run.number}/cancel`, { version: run.version }),
}
