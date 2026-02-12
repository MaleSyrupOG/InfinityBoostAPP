import { api } from './client'

export interface Service {
  id: string
  name: string
  category: string
  description: string
  price_eu: number
  price_us: number
  price_kr: number
  price_tw: number
  is_active: boolean
  image_url: string | null
  sort_order: number
  default_boosters_required: number
  game_id: string | null
  created_at: string
  options: ServiceOption[]
  game: GameBrief | null
}

export interface ServiceOption {
  id: string
  service_id: string
  name: string
  option_type: 'select' | 'number' | 'boolean'
  choices: { items: { value: string; label: string; price_modifier: number }[] } | null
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

export interface CreateServiceData {
  name: string
  category: string
  description: string
  price_eu: number
  price_us: number
  price_kr: number
  price_tw: number
  is_active?: boolean
  image_url?: string
  sort_order?: number
  default_boosters_required?: number
  game_id?: string | null
}

export const servicesApi = {
  list: (category?: string, game_id?: string) =>
    api.get('/services', { params: { category, game_id, active_only: true } }),
  listAll: (category?: string, game_id?: string) =>
    api.get('/services', { params: { category, game_id, active_only: false } }),
  get: (id: string) => api.get(`/services/${id}`),
  create: (data: CreateServiceData) => api.post('/services', data),
  update: (id: string, data: Partial<CreateServiceData>) =>
    api.put(`/services/${id}`, data),
  delete: (id: string) => api.delete(`/services/${id}`),
  uploadImage: (id: string, file: File) => {
    const formData = new FormData()
    formData.append('file', file)
    return api.post(`/services/${id}/image`, formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    })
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
      headers: { 'Content-Type': 'multipart/form-data' },
    })
  },
  getImportTemplate: () => api.get('/services/import/template'),
}
