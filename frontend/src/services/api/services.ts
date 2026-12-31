import { api } from './client'
import type { RaidPrice, RaidPriceData } from './raids'

export interface Service {
  id: string
  name: string
  category: string
  description: string
  plain_description: string | null
  price_eu: number
  price_us: number
  price_kr: number
  price_tw: number
  is_active: boolean
  image_url: string | null
  sort_order: number
  default_boosters_required: number
  role_template: Record<string, number> | null
  /** How many players fit in it. With this it is a raid: it is only sold in its runs, and its prices are the ones of its cheapest
   *  seat. */
  raid_max_players?: number | null
  /** What is sold in the runs of a raid. An order does not carry it. */
  raid_prices?: RaidPrice[]
  game_id: string | null
  created_at: string
  estimated_minutes: number | null
  options: ServiceOption[]
  game: GameBrief | null
}

export interface ChoiceItem {
  value: string
  label: string
  price_modifier: number
}

export interface ServiceOption {
  id: string
  service_id: string
  name: string
  option_type: 'select' | 'number' | 'boolean'
  choices: { items: ChoiceItem[] } | ChoiceItem[] | null
  min_value: number | null
  max_value: number | null
  price_per_unit: number | null
  boolean_price: number | null
  is_required: boolean
  sort_order: number
}

export interface GameBrief {
  id: string
  name: string
  slug: string
  subtitle: string | null
}

export interface Category {
  name: string
  slug: string
  icon: string
  service_count: number
}

/** What an order would cost now, before balances and the loyalty discount. */
export interface ServicePrice {
  total_gold: number
  full_price: number  // the same options without the sale
  sale_name: string | null
}

export interface CreateServiceData {
  name: string
  category: string
  description: string
  plain_description?: string | null
  price_eu: number
  price_us: number
  price_kr: number
  price_tw: number
  is_active?: boolean
  image_url?: string
  sort_order?: number
  estimated_minutes?: number | null
  default_boosters_required?: number
  role_template?: Record<string, number> | null
  raid_max_players?: number | null
  /** The whole list: what is missing is deleted. */
  raid_prices?: RaidPriceData[]
  game_id?: string | null
}

export const CATEGORY_DISPLAY: Record<string, string> = {
  MYTHIC_PLUS: 'Mythic+',
  RAID: 'Raids',
  PVP: 'PvP',
  LEVELING: 'Leveling',
  ACHIEVEMENT: 'Achievements',
  GOLD: 'Gold',
}
/** The name of a kind of service, and of what a booster says that they do, which has the word of the program in small letters. One that is
 *  not sold any more is not in the table: "Gift Card", as in Discord. */
export const categoryName = (category: string) => CATEGORY_DISPLAY[category.toUpperCase()]
  ?? category.toLowerCase().replace(/_/g, ' ').replace(/\b[a-z]/g, (letter) => letter.toUpperCase())

/** The kinds of work for a booster, to choose one. A game can have only some of them. */
export const WORK_CATEGORIES = ['MYTHIC_PLUS', 'RAID', 'PVP', 'LEVELING', 'ACHIEVEMENT']
export function categoryOptions(game?: { categories: string[] | null }): { value: string; label: string }[] {
  return (game?.categories?.length ? game.categories : WORK_CATEGORIES).map((value) => ({ value, label: categoryName(value) }))
}

/** What somebody can say that they boost: the kinds of service, with the word of their profile. */
export const SPECIALTIES = categoryOptions().map(({ value, label }) => ({ value: value.toLowerCase(), label }))
/** `/booster specialties` says the same in Discord (bot/specialties.py). */
export const ABOUT_SPECIALTIES = 'It counts when an admin looks for a booster for an order, and the public profile of a booster shows it.'
export const NO_SPECIALTIES = 'Choose none if you would rather not say it.'

export const categoriesApi = {
  list: (game_id?: string) =>
    api.get<Category[]>('/services/categories', { params: { game_id } }),
}

export const servicesApi = {
  list: (category?: string, game_id?: string, search?: string, price_min?: number, price_max?: number, region?: string) =>
    api.get('/services', { params: { category, game_id, search, price_min, price_max, region } }),
  /** Also the ones that are off, for who manages the catalogue. */
  listAll: (category?: string, game_id?: string) =>
    api.get('/services/all', { params: { category, game_id } }),
  get: (id: string) => api.get(`/services/${id}`),
  /** Why a service cannot be deleted. Null if it can. */
  checkDelete: (id: string) => api.get<{ refusal: string | null }>(`/services/${id}/delete-check`),
  getPrice: (id: string, region: string, selected_options: Record<string, unknown>) =>
    api.post<ServicePrice>(`/services/${id}/price`, { region, selected_options }),
  create: (data: CreateServiceData) => api.post('/services', data),
  update: (id: string, data: Partial<CreateServiceData>) =>
    api.put(`/services/${id}`, data),
  delete: (id: string) => api.delete(`/services/${id}`),
  uploadImage: (id: string, file: File) => {
    const formData = new FormData()
    formData.append('file', file)
    return api.post(`/services/${id}/image`, formData)
  },
  deleteImage: (id: string) => api.delete(`/services/${id}/image`),
  // Import/Export
  exportJson: (category?: string, includeInactive: boolean = true) =>
    api.get('/services/export/json', { params: { category, include_inactive: includeInactive } }),
  importJson: (file: File, updateExisting: boolean = false) => {
    const formData = new FormData()
    formData.append('file', file)
    return api.post('/services/import/json', formData, {
      params: { update_existing: updateExisting },
    })
  },
  getImportTemplate: () => api.get('/services/import/template'),
}
