import { api } from './client'

// Order Favorites
export interface OrderFavorite {
  id: string
  name: string
  service_id: string
  service_name: string
  character_name: string
  character_realm: string
  character_class: string | null
  faction: string
  region: string
  selected_options: Record<string, unknown> | null
  times_used: number
  last_used_at: string | null
  created_at: string
  /** Those of the next order. */
  required_boosters: number
}

export interface CreateFavoriteData {
  name: string
  service_id: string
  character_name: string
  character_realm: string
  character_class?: string
  faction: string
  region: string
  selected_options?: Record<string, unknown>
}

// Live Tracking
export interface LiveTracking {
  order_id: string
  order_number: string
  current_step: string | null
  step_name: string
  step_description: string
  step_order: number
  total_steps: number
  step_updated_at: string | null
  started_at: string | null
  estimated_completion: string | null
  service_name: string
}

// ETA
export interface OrderETA {
  order_id: string
  started_at: string | null
  estimated_minutes: number | null
  estimated_completion: string | null
  elapsed_minutes: number | null
  remaining_minutes: number | null
  progress_percent: number | null
}

// Screenshots
export interface OrderScreenshot {
  id: string
  order_id: string
  /** The link of the file. It ends after some minutes: PrivateImage asks for another. */
  image_url: string
  caption: string | null
  booster_name: string
  created_at: string
  can_delete: boolean
}

export const customerExperienceApi = {
  // Order Favorites
  getFavorites: () => api.get<OrderFavorite[]>('/customer/favorites'),
  createFavorite: (data: CreateFavoriteData) => api.post<OrderFavorite>('/customer/favorites', data),
  deleteFavorite: (id: string) => api.delete(`/customer/favorites/${id}`),
  /** `order_id`: see useOrderId. */
  reorderFromFavorite: (favoriteId: string, order_id?: string) =>
    api.post(`/customer/favorites/${favoriteId}/reorder`, null, { params: { order_id } }),

  // Live Tracking
  getTracking: (orderId: string) => api.get<LiveTracking>(`/orders/${orderId}/tracking`),
  updateTracking: (orderId: string, step: string) =>
    api.patch(`/orders/${orderId}/tracking`, { step }),

  // ETA
  getETA: (orderId: string) => api.get<OrderETA>(`/orders/${orderId}/eta`),

  // Screenshots
  getScreenshots: (orderId: string) => api.get<OrderScreenshot[]>(`/orders/${orderId}/screenshots`),
  uploadScreenshot: (orderId: string, file: File, caption?: string) => {
    const formData = new FormData()
    formData.append('file', file)
    if (caption) formData.append('caption', caption)
    return api.post<OrderScreenshot>(`/orders/${orderId}/screenshots`, formData)
  },
  deleteScreenshot: (orderId: string, screenshotId: string) =>
    api.delete(`/orders/${orderId}/screenshots/${screenshotId}`),
}
