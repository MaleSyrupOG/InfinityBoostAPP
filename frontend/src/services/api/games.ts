import { api } from './client'

export interface Game {
  id: string
  name: string
  slug: string
  subtitle: string | null
  description: string | null
  image_url: string | null
  is_active: boolean
  sort_order: number
  categories: string[] | null
  currency_name: string
  regions: string[] | null
  created_at: string
  service_count: number
}

export interface CreateGameData {
  name: string
  slug: string
  subtitle?: string | null
  description?: string | null
  image_url?: string | null
  is_active?: boolean
  sort_order?: number
  categories?: string[] | null
  currency_name?: string
  regions?: string[] | null
}

export const gamesApi = {
  list: () =>
    api.get<Game[]>('/games'),
  listAll: () =>
    api.get<Game[]>('/games/all'),
  get: (id: string) =>
    api.get<Game>(`/games/${id}`),
  create: (data: CreateGameData) =>
    api.post<Game>('/games', data),
  update: (id: string, data: Partial<CreateGameData>) =>
    api.put<Game>(`/games/${id}`, data),
  delete: (id: string) =>
    api.delete(`/games/${id}`),
  uploadImage: (id: string, file: File) => {
    const formData = new FormData()
    formData.append('file', file)
    return api.post(`/games/${id}/image`, formData)
  },
  deleteImage: (id: string) =>
    api.delete(`/games/${id}/image`),
}
