import axios, { AxiosError, InternalAxiosRequestConfig } from 'axios'

// Single source of truth for the backend base URL. Other modules MUST import
// `API_URL` from here instead of re-deriving it from `import.meta.env`.
export const API_URL = import.meta.env.VITE_API_URL || '/api'

/** Resolve a backend-relative path (e.g. /uploads/screenshots/foo.jpg) to a full URL.
 *  Only allows URLs from the backend origin or known CDN domains: the API gives the path of its own ones, and nothing of another website. */
export function resolveUploadUrl(path: string): string {
  if (path.startsWith('http')) {
    const trustedOrigins = [API_URL, 'https://cdn.discordapp.com']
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
  if (token && !config.headers.has('Authorization')) {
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

/** A phone can put a tab to sleep while it renews the session: the others wait for it this long. */
const LONGEST_WAIT_MS = 10_000

/** The tabs share the session, and the token that renews it is for one use: if two did it at once, one of them would be told that it is over. */
async function oneTabAtATime<T>(work: () => Promise<T>): Promise<T> {
  if (!navigator.locks) return work()  // an old browser
  const waiting = new AbortController()
  const timer = setTimeout(() => waiting.abort(), LONGEST_WAIT_MS)
  let hasBegun = false
  try {
    return await navigator.locks.request('token-refresh', { signal: waiting.signal }, () => {
      hasBegun = true
      clearTimeout(timer)
      return work()
    })
  } catch (error) {
    if (hasBegun) throw error
    return work()
  }
}

/** What one tab writes in localStorage reaches the others later: on a busy computer, seconds. A lock is there for all of them at once, so the tab that
 *  has used a token, or has signed out with it, says so with one, named after the end of that token. */
const SAID_MS = 60_000
type Said = 'used' | 'ended'
const lockOf = (what: Said, refreshToken: string) => `${what}-${refreshToken.slice(-16)}`
const say = (what: Said, refreshToken: string) => new Promise<void>((done) => {
  if (!navigator.locks) return done()
  const hold = () => { done(); return new Promise((end) => setTimeout(end, SAID_MS)) }
  navigator.locks.request(lockOf(what, refreshToken), { mode: 'shared' }, hold).catch(() => done())
})
const isSaid = async (what: Said, refreshToken: string) => !!(await navigator.locks?.query())?.held?.some(({ name }) => name === lockOf(what, refreshToken))

/** What this page hears when they signed out while it renewed the session, here or in another tab. */
export const SESSION_ENDED = 'session-ended'

/** They signed out in this tab. Another one can be renewing the session, and what it is given ends with it. */
export function forgetTokens(): void {
  const refreshToken = localStorage.getItem('refresh_token')
  clearAuthTokens()
  if (refreshToken) void say('ended', refreshToken)
}

/** The new token, or null if the session is over. If the API could not say it, because it asks to wait, fails or does not answer, the
 *  tokens stay and this throws why. */
async function attemptTokenRefresh(): Promise<string | null> {
  const refreshToken = localStorage.getItem('refresh_token')
  return refreshToken ? oneTabAtATime(() => renew(refreshToken)) : null
}

async function renew(refreshToken: string): Promise<string | null> {
  const isTheSame = () => localStorage.getItem('refresh_token') === refreshToken
  if (isTheSame() && await isSaid('used', refreshToken)) {
    const last = Date.now() + LONGEST_WAIT_MS
    while (isTheSame() && Date.now() < last) await new Promise((resolve) => setTimeout(resolve, 50))
    if (isTheSame()) throw new Error('Another tab has renewed the session, and it is not known here yet')  // it is not over
  }
  if (!isTheSame()) return localStorage.getItem('token')  // another tab did it while this one waited, or they signed out

  // Use plain axios calls to bypass our interceptors and avoid recursion
  let given: { access_token: string; refresh_token?: string }
  try {
    given = (await axios.post(`${API_URL}/auth/refresh`, { refresh_token: refreshToken })).data
  } catch (error) {
    if (saysNothing((error as AxiosError).response?.status)) throw error
    if (isTheSame()) clearAuthTokens()  // if not, another tab had just done it, and this one read what there was before
    return localStorage.getItem('token')
  }
  const { access_token, refresh_token: newRefresh } = given
  let hasEnded = await isSaid('ended', refreshToken)
  if (!hasEnded && isTheSame()) {
    localStorage.setItem('token', access_token)
    if (newRefresh) {
      localStorage.setItem('refresh_token', newRefresh)
    }
    await say('used', refreshToken)
    hasEnded = await isSaid('ended', refreshToken)
    if (!hasEnded) return access_token
    // They signed out between the first question and what was written. Whoever has signed in since then keeps what is theirs
    if (localStorage.getItem('refresh_token') === (newRefresh ?? refreshToken)) clearAuthTokens()
  }
  // They signed out meanwhile, and that could not end these ones: nobody has them
  axios.post(`${API_URL}/auth/logout`, { refresh_token: newRefresh }, { headers: { Authorization: `Bearer ${access_token}` } }).catch(() => {})
  if (hasEnded) window.dispatchEvent(new Event(SESSION_ENDED))  // it can have been in another tab, and this page has not heard of it yet
  return null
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
