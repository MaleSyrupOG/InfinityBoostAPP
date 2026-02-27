import axios from 'axios'

const API_URL = import.meta.env.VITE_API_URL || '/api'

export const api = axios.create({
  baseURL: API_URL,
  headers: {
    'Content-Type': 'application/json',
  },
})

// Add auth token to requests and fix Content-Type for FormData uploads
api.interceptors.request.use((config) => {
  const token = localStorage.getItem('token')
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  // When sending FormData, delete the default Content-Type so axios
  // auto-sets multipart/form-data with the required boundary parameter.
  if (config.data instanceof FormData) {
    delete config.headers['Content-Type']
  }
  return config
})

// Handle auth errors -- clear stale token on 401 but do NOT hard-redirect.
// AuthContext already handles 401 gracefully (sets user to null).
// A hard redirect (window.location.href = '/') would break public pages
// (e.g. /service/:id) when a stale token triggers a 401 on /auth/me.
// 429 (rate limited) must NOT trigger token removal.
api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401) {
      localStorage.removeItem('token')
    }
    return Promise.reject(error)
  }
)
