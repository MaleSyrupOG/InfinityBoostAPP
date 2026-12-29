import { api } from './client'

export interface Notification {
  id: string
  type: string
  title: string
  message: string
  is_read: boolean
  order_number: string | null
  url: string | null  // the page that it is about, if it is another one
  created_at: string
}

export const notificationsApi = {
  list: (params?: { unread_only?: boolean; page?: number; page_size?: number }) =>
    api.get('/notifications', { params }),
  getUnreadCount: () => api.get('/notifications/unread-count'),
  markAsRead: (id: string) => api.post(`/notifications/${id}/read`),
  markAllAsRead: () => api.post('/notifications/read-all'),
  delete: (id: string) => api.delete(`/notifications/${id}`),
}
