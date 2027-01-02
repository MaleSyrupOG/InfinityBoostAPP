import { createContext, useContext, useState, useEffect, useCallback, useRef, ReactNode } from 'react'
import { AxiosError } from 'axios'
import { User, authApi } from '../services/api'
import { forgetTokens, saysNothing, SESSION_ENDED } from '../services/api/client'
import { currentSubscription } from '../services/pushNotifications'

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
  /** Ends all of their sessions, also this one. It throws if the API did not do it, and then nothing ended. */
  logoutEverywhere: () => Promise<void>
  /** False if the API did not say who they are. */
  refreshUser: () => Promise<boolean>
}

const IDLE_LIMIT_MS = 30 * 60 * 1000
const LAST_ACTIVITY_KEY = 'last_activity'

const AuthContext = createContext<AuthContextType | undefined>(undefined)

/** Nobody who uses this browser afterwards reads the notices of whoever left. It asks again for them when somebody signs in. */
async function stopNotices(subscription: PushSubscription | null) {
  if (!subscription) return
  localStorage.removeItem('notification-prompt-dismissed')
  await subscription.unsubscribe().catch(() => {})  // the API has forgotten it, or it will when the browser says that it is not there
}

/** What is left of a session, on the server and in this browser, once the page has forgotten it. Nobody waits for it: a server that does not
 *  answer keeps nobody signed in here. */
async function endSession(token: string | null, refreshToken?: string) {
  const subscription = await currentSubscription()
  authApi.logout(token, refreshToken, subscription?.endpoint).catch(() => {
    // The access token ends in 15 minutes, and the other one when nobody renews it
  })
  await stopNotices(subscription)
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  // Why it could not be read, with the seconds that the API asks to wait
  const [unread, setUnread] = useState<{ wait: number } | null>(null)
  const [isAsking, setIsAsking] = useState(false)
  // How many times it has ended, or begun, in this page. An answer about the one of before comes too late: it is of somebody who has left
  const session = useRef(0)

  const refreshUser = useCallback(async () => {
    const asked = session.current
    setIsAsking(true)
    try {
      const response = await authApi.getMe()
      if (session.current !== asked) return false
      setUser(response.data)
      setUnread(null)
      return true
    } catch (error) {
      if (session.current !== asked) return false
      const answer = (error instanceof AxiosError) ? error.response : undefined
      const status = answer?.status
      if (status === 401) {
        // The 401 interceptor in client.ts will attempt a token refresh
        // automatically. If we still get a 401 here, the refresh failed
        // and tokens were already cleared by the interceptor.
        localStorage.removeItem('token')
        localStorage.removeItem('refresh_token')
        setUser(null)
        void currentSubscription().then(stopNotices)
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
      void currentSubscription().then(stopNotices)  // of a session that ended without this page: another request found that it was over
    }
  }, [refreshUser])

  const login = useCallback((token: string, userData: User, refreshToken?: string) => {
    session.current += 1
    localStorage.setItem('token', token)
    if (refreshToken) {
      localStorage.setItem('refresh_token', refreshToken)
    }
    setUser(userData)
    setUnread(null)
  }, [])

  const forgetSession = useCallback(() => {
    session.current += 1
    forgetTokens()
    setUser(null)
    setUnread(null)
  }, [])

  const logout = useCallback(() => {
    void endSession(localStorage.getItem('token'), localStorage.getItem('refresh_token') || undefined)
    forgetSession()
  }, [forgetSession])

  const logoutEverywhere = useCallback(async () => {
    await authApi.logoutEverywhere()
    void currentSubscription().then(stopNotices)
    forgetSession()
  }, [forgetSession])

  // The tabs share the session: when it ends in one of them, the others do not go on showing whose it was. One that was asleep hears it late,
  // when somebody can have signed in again
  useEffect(() => {
    const forget = () => {
      session.current += 1
      setUser(null)
      setUnread(null)
    }
    const onChange = ({ key }: StorageEvent) => { if (key === 'token' && !localStorage.getItem('token')) forget() }
    window.addEventListener('storage', onChange)
    window.addEventListener(SESSION_ENDED, forget)
    return () => {
      window.removeEventListener('storage', onChange)
      window.removeEventListener(SESSION_ENDED, forget)
    }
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
        logoutEverywhere,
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
