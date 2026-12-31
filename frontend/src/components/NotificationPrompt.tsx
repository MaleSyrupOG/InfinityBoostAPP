import { useState, useEffect, useRef } from 'react'
import { Bell, X } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { hasRole } from '../services/api/auth'
import {
  isPushSupported,
  getPermissionStatus,
  subscribeToPush,
  isSubscribed
} from '../services/pushNotifications'

export function NotificationPrompt() {
  const { isAuthenticated, user } = useAuth()
  const [showPrompt, setShowPrompt] = useState(false)
  const [isLoading, setIsLoading] = useState(false)
  const saidOf = useRef<string>(undefined)

  useEffect(() => {
    if (!isAuthenticated || !user) {
      setShowPrompt(false)
      return
    }

    if (!isPushSupported()) {
      setShowPrompt(false)
      return
    }

    const checkStatus = async () => {
      const permission = getPermissionStatus()

      if (permission === 'denied') {
        setShowPrompt(false)
        return
      }

      if (permission === 'granted') {
        const alreadySubscribed = await isSubscribed()
        if (alreadySubscribed) {
          setShowPrompt(false)
          // The API can have forgotten this browser: they signed out everywhere, or the session of before was of somebody else
          if (saidOf.current !== user.id) {
            saidOf.current = user.id
            await subscribeToPush()
          }
          return
        }
      }

      const dismissed = localStorage.getItem('notification-prompt-dismissed')
      if (dismissed) {
        const dismissedDate = new Date(dismissed)
        const daysSinceDismissal = (Date.now() - dismissedDate.getTime()) / (1000 * 60 * 60 * 24)
        if (daysSinceDismissal < 7) {
          setShowPrompt(false)
          return
        }
      }

      // Delay showing prompt
      const delay = hasRole(user, 'booster') || hasRole(user, 'admin') ? 3000 : 10000
      setTimeout(() => setShowPrompt(true), delay)
    }

    checkStatus()
  }, [isAuthenticated, user])

  const handleEnable = async () => {
    setIsLoading(true)
    try {
      await subscribeToPush()
    } catch (error) {
      console.error('Failed to enable notifications:', error)
    } finally {
      setIsLoading(false)
      setShowPrompt(false)
      localStorage.setItem('notification-prompt-dismissed', new Date().toISOString())
    }
  }

  const handleDismiss = () => {
    setShowPrompt(false)
    localStorage.setItem('notification-prompt-dismissed', new Date().toISOString())
  }

  if (!showPrompt) return null

  return (
    <div
      className={`fixed bottom-[4.5rem] left-4 z-50 transition-all duration-300 ${
        showPrompt ? 'opacity-100 translate-y-0' : 'opacity-0 translate-y-4'
      }`}
    >
      <div className="bg-[#1a1a2e] border border-midnight-purple/30 rounded-lg shadow-lg flex items-center gap-2 pl-3 max-w-[min(20rem,calc(100vw-5.5rem))]">
        <div className="w-8 h-8 bg-midnight-purple/20 rounded-md flex items-center justify-center flex-shrink-0">
          <Bell size={16} className="text-wow-gold" aria-hidden="true" />
        </div>

        <p className="text-xs text-gray-300 flex-1 min-w-0">
          <span className="text-wow-gold">Enable notifications</span> for order updates
        </p>

        <button
          onClick={handleEnable}
          disabled={isLoading}
          className="px-3 min-h-[36px] max-md:min-h-[44px] bg-midnight-purple text-white text-xs font-medium rounded hover:bg-midnight-purple/80 transition-colors flex-shrink-0 disabled:opacity-50"
        >
          {isLoading ? 'Enabling...' : 'Enable'}
        </button>

        <button
          onClick={handleDismiss}
          className="flex h-11 w-11 items-center justify-center text-gray-400 hover:text-white transition-colors flex-shrink-0"
          aria-label="Dismiss"
        >
          <X size={16} aria-hidden="true" />
        </button>
      </div>
    </div>
  )
}
