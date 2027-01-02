import { useState, useEffect, useRef } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { Bell, X } from 'lucide-react'
import { toast } from 'sonner'
import { useAuth } from '../context/AuthContext'
import { isTooSoonToOffer, useNotificationsHere, waitToOffer } from '../hooks/useNotificationsHere'
import { hasRole } from '../services/api/auth'
import {
  isPushSupported,
  getPermissionStatus,
  notificationsHere,
  subscribeToPush,
  isSubscribed
} from '../services/pushNotifications'

export function NotificationPrompt() {
  const { isAuthenticated, user } = useAuth()
  const queryClient = useQueryClient()
  const [showPrompt, setShowPrompt] = useState(false)
  const { state, isTooSoon, turn } = useNotificationsHere()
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
            void queryClient.invalidateQueries({ queryKey: ['notifications-here'] })  // Settings says how it went
          }
          return
        }
      }

      if (isTooSoonToOffer()) {
        setShowPrompt(false)
        return
      }

      // Delay showing prompt
      const delay = hasRole(user, 'booster') || hasRole(user, 'admin') ? 3000 : 10000
      // Looked at then, and not before: on the first visit its worker is still on its way. Without one they would wait for it for ever
      setTimeout(async () => { if (await notificationsHere() === 'off') setShowPrompt(true) }, delay)
    }

    checkStatus()
  }, [isAuthenticated, user, queryClient])

  const handleEnable = () => turn.mutate(true, {
    onSuccess: (isOn) => {
      if (isOn) toast.success('Notifications are on. You can turn them off in Settings')
      // Whoever said no to the browser knows it
      else if (getPermissionStatus() === 'granted') toast.error('Notifications could not be turned on. You can try again in Settings.')
    },
    onSettled: () => setShowPrompt(false),
  })

  const handleDismiss = () => {
    setShowPrompt(false)
    waitToOffer()
  }

  // They can have chosen in Settings since
  if (!showPrompt || state === 'on' || isTooSoon) return null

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
          disabled={turn.isPending}
          className="px-3 min-h-[36px] max-md:min-h-[44px] bg-midnight-purple text-white text-xs font-medium rounded hover:bg-midnight-purple/80 transition-colors flex-shrink-0 disabled:opacity-50"
        >
          {turn.isPending ? 'Enabling...' : 'Enable'}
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
