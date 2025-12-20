import { useState, useEffect } from 'react'
import { useAuth } from '../context/AuthContext'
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
  const [subscribed, setSubscribed] = useState(false)

  useEffect(() => {
    // Only show for authenticated users
    if (!isAuthenticated || !user) {
      setShowPrompt(false)
      return
    }

    // Check if push is supported
    if (!isPushSupported()) {
      setShowPrompt(false)
      return
    }

    // Check current permission and subscription status
    const checkStatus = async () => {
      const permission = getPermissionStatus()

      // If already denied or granted, don't show prompt
      if (permission === 'denied') {
        setShowPrompt(false)
        return
      }

      if (permission === 'granted') {
        // Check if actually subscribed
        const alreadySubscribed = await isSubscribed()
        setSubscribed(alreadySubscribed)

        if (alreadySubscribed) {
          setShowPrompt(false)
          return
        }
      }

      // Check if user has dismissed the prompt before
      const dismissed = localStorage.getItem('notification-prompt-dismissed')
      if (dismissed) {
        // Check if it's been more than 7 days since dismissal
        const dismissedDate = new Date(dismissed)
        const daysSinceDismissal = (Date.now() - dismissedDate.getTime()) / (1000 * 60 * 60 * 24)
        if (daysSinceDismissal < 7) {
          setShowPrompt(false)
          return
        }
      }

      // Show prompt for boosters/admins more aggressively
      if (user.role === 'booster' || user.role === 'admin') {
        setShowPrompt(true)
      } else {
        // For customers, only show after they've been on the site for a bit
        setTimeout(() => setShowPrompt(true), 10000)
      }
    }

    checkStatus()
  }, [isAuthenticated, user])

  const handleEnable = async () => {
    setIsLoading(true)
    try {
      const success = await subscribeToPush()
      if (success) {
        setSubscribed(true)
        setShowPrompt(false)
      }
    } catch (error) {
      console.error('Failed to enable notifications:', error)
    }
    setIsLoading(false)
  }

  const handleDismiss = () => {
    setShowPrompt(false)
    localStorage.setItem('notification-prompt-dismissed', new Date().toISOString())
  }

  if (!showPrompt) return null

  return (
    <div className="fixed bottom-20 left-4 right-4 z-40 animate-slide-up sm:left-auto sm:right-4 sm:max-w-sm">
      <div className="bg-wow-darker border border-midnight-purple/50 rounded-lg p-4 shadow-xl">
        <div className="flex items-start gap-3">
          <div className="flex-shrink-0 w-10 h-10 bg-midnight-purple/30 rounded-lg flex items-center justify-center">
            <svg className="w-5 h-5 text-wow-gold" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 17h5l-1.405-1.405A2.032 2.032 0 0118 14.158V11a6.002 6.002 0 00-4-5.659V5a2 2 0 10-4 0v.341C7.67 6.165 6 8.388 6 11v3.159c0 .538-.214 1.055-.595 1.436L4 17h5m6 0v1a3 3 0 11-6 0v-1m6 0H9" />
            </svg>
          </div>
          <div className="flex-1">
            <h3 className="font-semibold text-white text-sm">Enable Notifications</h3>
            <p className="text-gray-400 text-xs mt-1">
              {user?.role === 'booster' || user?.role === 'admin'
                ? 'Get instant alerts for new orders and updates.'
                : 'Stay updated on your order progress.'}
            </p>
          </div>
        </div>
        <div className="flex gap-2 mt-3">
          <button
            onClick={handleEnable}
            disabled={isLoading}
            className="flex-1 btn-primary text-sm py-2 disabled:opacity-50"
          >
            {isLoading ? 'Enabling...' : 'Enable'}
          </button>
          <button
            onClick={handleDismiss}
            className="px-4 py-2 text-sm text-gray-400 hover:text-white transition-colors"
          >
            Later
          </button>
        </div>
      </div>
    </div>
  )
}
