import { useState, useEffect, useRef } from 'react'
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
      className={`fixed bottom-16 right-4 z-50 transition-all duration-300 ${
        showPrompt ? 'opacity-100 translate-y-0' : 'opacity-0 translate-y-4'
      }`}
    >
      <div className="bg-[#1a1a2e] border border-midnight-purple/30 rounded-lg shadow-lg flex items-center gap-3 pl-3 pr-2 py-2 max-w-xs">
        <div className="w-8 h-8 bg-midnight-purple/20 rounded-md flex items-center justify-center flex-shrink-0">
          <svg className="w-4 h-4 text-wow-gold" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 17h5l-1.405-1.405A2.032 2.032 0 0118 14.158V11a6.002 6.002 0 00-4-5.659V5a2 2 0 10-4 0v.341C7.67 6.165 6 8.388 6 11v3.159c0 .538-.214 1.055-.595 1.436L4 17h5m6 0v1a3 3 0 11-6 0v-1m6 0H9" />
          </svg>
        </div>

        <p className="text-xs text-gray-300 flex-1 min-w-0">
          <span className="text-wow-gold">Enable notifications</span> for order updates
        </p>

        <button
          onClick={handleEnable}
          disabled={isLoading}
          className="px-2.5 py-1 bg-midnight-purple text-white text-xs font-medium rounded hover:bg-midnight-purple/80 transition-colors flex-shrink-0 disabled:opacity-50"
        >
          {isLoading ? '...' : 'Enable'}
        </button>

        <button
          onClick={handleDismiss}
          className="p-1 text-gray-500 hover:text-gray-300 transition-colors flex-shrink-0"
          aria-label="Dismiss"
        >
          <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
          </svg>
        </button>
      </div>
    </div>
  )
}
