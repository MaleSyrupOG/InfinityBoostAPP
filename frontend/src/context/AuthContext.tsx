import { createContext, useContext, useState, useEffect, useCallback, ReactNode } from 'react'
import { AxiosError } from 'axios'
import { User, authApi } from '../services/api'
import { saysNothing } from '../services/api/client'

interface AuthContextType {
  user: User | null
  isLoading: boolean
  isAuthenticated: boolean
  /** They have a session, and the API could not say of whom: it asked to wait, or it did not answer. It is not over. */
  isUnread: boolean
  /** It is asked again without anybody doing anything, because the API said when. */
  asksAgain: boolean
  isAsking: boolean
  login: (token: string, user: User, refreshToken?: string) => void
  logout: () => void
  /** False if the API did not say who they are. */
  refreshUser: () => Promise<boolean>
}

const IDLE_LIMIT_MS = 30 * 60 * 1000
const LAST_ACTIVITY_KEY = 'last_activity'

const AuthContext = createContext<AuthContextType | undefined>(undefined)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  // Why it could not be read, with the seconds that the API asks to wait
  const [unread, setUnread] = useState<{ wait: number } | null>(null)
  const [isAsking, setIsAsking] = useState(false)

  const refreshUser = useCallback(async () => {
    setIsAsking(true)
    try {
      const response = await authApi.getMe()
      setUser(response.data)
      setUnread(null)
      return true
    } catch (error) {
      const answer = (error instanceof AxiosError) ? error.response : undefined
      const status = answer?.status
      if (status === 401) {
        // The 401 interceptor in client.ts will attempt a token refresh
        // automatically. If we still get a 401 here, the refresh failed
        // and tokens were already cleared by the interceptor.
        localStorage.removeItem('token')
        localStorage.removeItem('refresh_token')
        setUser(null)
      }
      // On 429 (rate limited) or network errors, leave token and user intact
      // to avoid logout cascades when the server is temporarily unavailable
      setUnread(saysNothing(status) ? { wait: Number(answer?.headers['retry-after']) || 0 } : null)
      return false
    } finally {
      setIsLoading(false)
      setIsAsking(false)
    }
  }, [])

  const isUnread = !user && !!unread
  const wait = isUnread ? unread.wait : 0
  useEffect(() => {
    if (!wait) return
    const timer = setTimeout(refreshUser, wait * 1000)
    return () => clearTimeout(timer)
  }, [unread, wait, refreshUser])

  useEffect(() => {
    const token = localStorage.getItem('token')
    if (token) {
      refreshUser()
    } else {
      setIsLoading(false)
    }
  }, [refreshUser])

  const login = useCallback((token: string, userData: User, refreshToken?: string) => {
    localStorage.setItem('token', token)
    if (refreshToken) {
      localStorage.setItem('refresh_token', refreshToken)
    }
    setUser(userData)
    setUnread(null)
  }, [])

  const logout = useCallback(() => {
    const refreshToken = localStorage.getItem('refresh_token') || undefined
    // Fire-and-forget: call backend logout to revoke tokens server-side.
    // Even if this fails, we clear local state immediately.
    authApi.logout(refreshToken).catch(() => {
      // Swallowing intentionally: user experience takes priority over
      // server-side revocation. The access token will expire shortly (15 min)
      // and the refresh token TTL will handle eventual cleanup.
    })
    localStorage.removeItem('token')
    localStorage.removeItem('refresh_token')
    setUser(null)
    setUnread(null)
  }, [])

  // Ends a session that nobody uses. The tabs share the tokens, so they share the last
  // activity too: a forgotten tab must not end the session of the one in use.
  const isAuthenticated = !!user
  useEffect(() => {
    if (!isAuthenticated) return

    const isIdle = () => Date.now() - Number(localStorage.getItem(LAST_ACTIVITY_KEY)) > IDLE_LIMIT_MS
    let saved = 0
    const markActive = () => {
      const now = Date.now()
      if (now - saved < 1000) return // scrolling fires many events
      saved = now
      localStorage.setItem(LAST_ACTIVITY_KEY, String(now))
    }
    // After a sleep, the first click can come before the timer: it must not revive the session.
    const onActivity = () => isIdle() ? logout() : markActive()

    markActive()
    const events = ['mousedown', 'keydown', 'scroll', 'touchstart'] as const
    events.forEach(e => window.addEventListener(e, onActivity))

    const interval = setInterval(() => {
      if (isIdle()) logout()
    }, 60_000)

    return () => {
      events.forEach(e => window.removeEventListener(e, onActivity))
      clearInterval(interval)
    }
  }, [isAuthenticated, logout])

  return (
    <AuthContext.Provider
      value={{
        user,
        isLoading,
        isAuthenticated,
        isUnread,
        asksAgain: wait > 0,
        isAsking,
        login,
        logout,
        refreshUser,
      }}
    >
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth() {
  const context = useContext(AuthContext)
  if (context === undefined) {
    throw new Error('useAuth must be used within an AuthProvider')
  }
  return context
}
