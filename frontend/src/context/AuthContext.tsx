import { createContext, useContext, useState, useEffect, useCallback, ReactNode } from 'react'
import { AxiosError } from 'axios'
import { User, authApi } from '../services/api'

interface AuthContextType {
  user: User | null
  isLoading: boolean
  isAuthenticated: boolean
  login: (token: string, user: User) => void
  logout: () => void
  refreshUser: () => Promise<void>
}

const AuthContext = createContext<AuthContextType | undefined>(undefined)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [isLoading, setIsLoading] = useState(true)

  const refreshUser = useCallback(async () => {
    try {
      const response = await authApi.getMe()
      setUser(response.data)
    } catch (error) {
      const status = (error instanceof AxiosError) ? error.response?.status : undefined
      if (status === 401) {
        localStorage.removeItem('token')
        setUser(null)
      }
      // On 429 (rate limited) or network errors, leave token and user intact
      // to avoid logout cascades when the server is temporarily unavailable
    } finally {
      setIsLoading(false)
    }
  }, [])

  useEffect(() => {
    const token = localStorage.getItem('token')
    if (token) {
      refreshUser()
    } else {
      setIsLoading(false)
    }
  }, [refreshUser])

  const login = (token: string, userData: User) => {
    localStorage.setItem('token', token)
    setUser(userData)
  }

  const logout = useCallback(() => {
    localStorage.removeItem('token')
    setUser(null)
  }, [])

  useEffect(() => {
    const token = localStorage.getItem('token')
    if (!token) return

    let lastActivity = Date.now()
    const TIMEOUT = 30 * 60 * 1000

    const resetTimer = () => { lastActivity = Date.now() }
    const events = ['mousedown', 'keydown', 'scroll', 'touchstart'] as const
    events.forEach(e => window.addEventListener(e, resetTimer))

    const interval = setInterval(() => {
      if (Date.now() - lastActivity > TIMEOUT) {
        logout()
      }
    }, 60_000)

    return () => {
      events.forEach(e => window.removeEventListener(e, resetTimer))
      clearInterval(interval)
    }
  }, [logout])

  return (
    <AuthContext.Provider
      value={{
        user,
        isLoading,
        isAuthenticated: !!user,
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
