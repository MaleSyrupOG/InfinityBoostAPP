import axios, { AxiosError, InternalAxiosRequestConfig } from 'axios'

// Single source of truth for the backend base URL. Other modules MUST import
// `API_URL` from here instead of re-deriving it from `import.meta.env`.
export const API_URL = import.meta.env.VITE_API_URL || '/api'

/** Resolve a backend-relative path (e.g. /uploads/screenshots/foo.jpg) to a full URL.
 *  Only allows URLs from the backend origin or known CDN domains. */
export function resolveUploadUrl(path: string): string {
  if (path.startsWith('http')) {
    const trustedOrigins = [API_URL, 'https://api.infinityboost.me', 'https://cdn.discordapp.com']
    if (trustedOrigins.some(origin => path.startsWith(origin))) return path
    // Untrusted absolute URL — treat as relative to avoid external redirects
    return `${API_URL}${path}`
  }
  return `${API_URL}${path}`
}

/** What every list with pages takes: what is searched and put in order is all of it, and not the page that comes. */
export interface AskedOfTheApi {
  search?: string
  sort?: string
  direction?: 'asc' | 'desc'
  page?: number
  page_size?: number
}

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

// ---- Token refresh on 401 ----
// Prevents infinite loops: only one refresh attempt is made per failed request.
// While a refresh is in flight, subsequent 401s queue behind the same promise.
let isRefreshing = false
let refreshPromise: Promise<string | null> | null = null

interface RetryableConfig extends InternalAxiosRequestConfig {
  _retried?: boolean
}

function clearAuthTokens(): void {
  localStorage.removeItem('token')
  localStorage.removeItem('refresh_token')
}

/** An answer that says nothing of a session: too many requests, or a server that fails or is not there. */
export const saysNothing = (status?: number): boolean => !status || status === 429 || status >= 500

/** The new token, or null if the session is over. If the API could not say it, because it asks to wait, fails or does not answer, the
 *  tokens stay and this throws why. */
async function attemptTokenRefresh(): Promise<string | null> {
  const refreshToken = localStorage.getItem('refresh_token')
  if (!refreshToken) return null

  try {
    // Use a plain axios call to bypass our interceptors and avoid recursion
    const response = await axios.post(`${API_URL}/auth/refresh`, {
      refresh_token: refreshToken,
    })
    const { access_token, refresh_token: newRefresh } = response.data
    localStorage.setItem('token', access_token)
    if (newRefresh) {
      localStorage.setItem('refresh_token', newRefresh)
    }
    return access_token
  } catch (error) {
    if (saysNothing((error as AxiosError).response?.status)) throw error
    clearAuthTokens()
    return null
  }
}

// Handle auth errors with automatic token refresh.
// On 401, attempt to refresh the access token using the refresh token.
// If refresh succeeds, retry the original request with the new token.
// If refresh is refused or no refresh token exists, clear all tokens.
// 429 (rate limited) must NOT trigger token removal, neither here nor in the refresh: then the request fails with that.
api.interceptors.response.use(
  (response) => response,
  async (error: AxiosError) => {
    const originalRequest = error.config as RetryableConfig | undefined
    if (
      error.response?.status === 401 &&
      originalRequest &&
      !originalRequest._retried
    ) {
      originalRequest._retried = true

      // Coalesce concurrent refresh attempts into one request
      if (!isRefreshing) {
        isRefreshing = true
        refreshPromise = attemptTokenRefresh().finally(() => {
          isRefreshing = false
          refreshPromise = null
        })
      }

      // Capture promise ref before finally() can clear it
      const pendingRefresh = refreshPromise
      const newToken = await pendingRefresh
      if (newToken) {
        originalRequest.headers.Authorization = `Bearer ${newToken}`
        return api(originalRequest)
      }

      // Refresh failed — clear tokens (already done in attemptTokenRefresh)
      return Promise.reject(error)
    }

    // Non-401 or already retried — pass through
    if (error.response?.status === 401) {
      clearAuthTokens()
    }
    return Promise.reject(error)
  }
)
