import { useState, useRef, useEffect } from 'react'
import { keepPreviousData, useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { notificationsApi, Notification } from '../services/api'
import { Link, useNavigate } from 'react-router'
import { Bell as BellIcon, X } from 'lucide-react'
import { ROUTES } from '../constants/routes'
import { orderStatus } from '../utils/status'
import { showTimes, timeAgo } from '../utils/format'
import { SectionErrorBoundary } from './ErrorBoundary'
import { FailedQuery } from './ui/QueryError'
import { pressed } from './ui/RowCard'

/** A notice of a change of an order looks like its status, as its message of Discord does. */
const ofStatus = (status: string) => {
  const { className, icon = '🔔' } = orderStatus(status)
  return { color: className.split(' ')[1], icon }
}

/** How many are there at first, and how many more each time. The API gives no more than these in one answer. */
const FIRST = 10, MORE = 20, MOST = 1000

/** The page that a notice opens, and what its link says. */
function pageOf({ url, order_number }: Notification): [string, string] | null {
  if (url) return [url, url.startsWith('/admin/orders/') && !url.startsWith(ROUTES.adminDisputes) ? 'View Order' : 'Open']
  return order_number ? [`/lookup?order=${order_number}`, 'View Order'] : null
}

const notificationConfig: Record<string, { color: string; icon: string }> = {
  order_created: { color: 'text-blue-400', icon: '📦' },
  order_confirmed: ofStatus('confirmed'),
  order_in_progress: ofStatus('in_progress'),
  order_completed: ofStatus('completed'),
  order_cancelled: ofStatus('cancelled'),
  price_set: { color: 'text-purple-400', icon: '💰' },
  booster_assigned: { color: 'text-teal-400', icon: '👤' },
  progress_update: { color: 'text-blue-400', icon: '📊' },
  payment_received: { color: 'text-green-400', icon: '💵' },
  referral_reward: { color: 'text-wow-gold', icon: '🎁' },
}

/** It is on every page, outside of what each one shows: if it fails, the page goes on without it. */
export default function NotificationBell() {
  return (
    <SectionErrorBoundary
      sectionName="Notifications"
      fallback={(retry) => (
        <span role="alert" className="max-w-40 text-xs text-red-400">
          We couldn't load your notifications. <button type="button" onClick={retry} className="underline hover:text-red-300">Try again</button>
        </span>
      )}
    >
      <Bell />
    </SectionErrorBoundary>
  )
}

function Bell() {
  const [isOpen, setIsOpen] = useState(false)
  const [shown, setShown] = useState(FIRST)
  const [isMoreMissing, setIsMoreMissing] = useState(false)
  const dropdownRef = useRef<HTMLDivElement>(null)
  const queryClient = useQueryClient(), navigate = useNavigate()

  // Close dropdown when clicking outside
  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (dropdownRef.current && !dropdownRef.current.contains(event.target as Node)) {
        setIsOpen(false)
      }
    }

    document.addEventListener('mousedown', handleClickOutside)
    return () => document.removeEventListener('mousedown', handleClickOutside)
  }, [])

  const { data: unreadData } = useQuery({
    queryKey: ['notifications-unread-count'],
    queryFn: () => notificationsApi.getUnreadCount(),
    refetchInterval: 30000, // Refetch every 30 seconds
  })

  // The ones that are there are one request, and not one for each time that somebody asked for more: each notice that arrives reads them again
  const notificationsQuery = useQuery({
    queryKey: ['notifications', shown],
    queryFn: () => notificationsApi.list({ page_size: shown }),
    placeholderData: keepPreviousData,
    enabled: isOpen,
  })
  const { data: notificationsData, isLoading, isLoadingError, isPlaceholderData } = notificationsQuery
  // More of them could not be read: the ones that were there stay
  if (isLoadingError && shown > FIRST) {
    setShown(Math.max(FIRST, shown - MORE))
    setIsMoreMissing(true)
  }

  const markAsReadMutation = useMutation({
    mutationFn: (id: string) => notificationsApi.markAsRead(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['notifications'] })
      queryClient.invalidateQueries({ queryKey: ['notifications-unread-count'] })
    },
  })

  const markAllAsReadMutation = useMutation({
    mutationFn: () => notificationsApi.markAllAsRead(),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['notifications'] })
      queryClient.invalidateQueries({ queryKey: ['notifications-unread-count'] })
    },
  })

  const deleteMutation = useMutation({
    mutationFn: (id: string) => notificationsApi.delete(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['notifications'] })
      queryClient.invalidateQueries({ queryKey: ['notifications-unread-count'] })
    },
  })

  const unreadCount = unreadData?.data?.unread_count || 0
  const notifications: Notification[] = notificationsData?.data?.notifications || []
  const hasMore = isPlaceholderData || shown < Math.min(notificationsData?.data?.total ?? 0, MOST)

  const read = ({ id, is_read }: Notification) => {
    if (!is_read) markAsReadMutation.mutate(id)
  }

  // On a phone the list is as wide as the header that has the bell, and not as the bell
  return (
    <div className="sm:relative" ref={dropdownRef}>
      <button
        onClick={() => setIsOpen(!isOpen)}
        className="relative p-2 text-midnight-silver/80 hover:text-wow-gold transition-colors"
        aria-label="Notifications"
      >
        <BellIcon size={24} aria-hidden="true" />
        {unreadCount > 0 && (
          <span className="absolute -top-1 -right-1 flex items-center justify-center min-w-[20px] h-5 px-1 text-xs font-bold bg-red-500 text-white rounded-full">
            {unreadCount > 99 ? '99+' : unreadCount}
          </span>
        )}
      </button>

      {isOpen && (
        <div className="absolute inset-x-2 top-full sm:left-auto sm:right-0 mt-2 sm:w-96 bg-wow-card border border-midnight-purple/30 rounded-lg shadow-lg z-50 overflow-hidden">
          <div className="flex items-center justify-between px-4 py-3 border-b border-gray-700">
            <h3 className="font-semibold">Notifications</h3>
            {unreadCount > 0 && (
              <button
                onClick={() => markAllAsReadMutation.mutate()}
                className="text-sm max-md:min-h-[44px] text-wow-gold hover:underline"
                disabled={markAllAsReadMutation.isPending}
              >
                Mark All as Read
              </button>
            )}
          </div>

          {/* The smooth scroll of the page would take the wheel, and nothing in here would move */}
          <div className="max-h-[min(24rem,calc(100dvh-13rem))] overflow-y-auto" data-lenis-prevent>
            {isLoading ? (
              <div className="p-4 text-center text-gray-400">Loading...</div>
            ) : isLoadingError ? (
              <div className="p-4"><FailedQuery query={notificationsQuery} what="your notifications" /></div>
            ) : notifications.length === 0 ? (
              <p className="p-8 text-center text-gray-400">No notifications yet</p>
            ) : (
              notifications.map((notification) => {
                const config = notificationConfig[notification.type] || {
                  color: 'text-gray-400',
                  icon: '🔔',
                }
                const link = pageOf(notification)

                return (
                  <div
                    key={notification.id}
                    className={`group block px-4 py-3 border-b border-gray-800 transition-colors ${link ? 'cursor-pointer hover:bg-wow-accent/30' : ''} ${
                      !notification.is_read ? 'bg-midnight-void/50' : ''
                    }`}
                    onClick={pressed(() => {
                      read(notification)
                      if (!link) return
                      setIsOpen(false)
                      navigate(link[0])
                    })}
                  >
                    <div className="flex items-start space-x-3">
                      <span className="text-xl flex-shrink-0">{config.icon}</span>
                      <div className="flex-1 min-w-0">
                        <p className={`font-medium break-words ${config.color}`}>
                          {notification.title}
                        </p>
                        {/* Whole: no other page has it, and a notice for the admins can be a list */}
                        <p className="max-h-40 overflow-y-auto whitespace-pre-line break-words text-sm text-gray-400">
                          {showTimes(notification.message)}
                        </p>
                        <div className="flex items-center justify-between mt-1">
                          {link && (
                            <Link
                              to={link[0]}
                              onClick={() => { read(notification); setIsOpen(false) }}
                              className="text-xs text-wow-gold hover:underline"
                            >
                              {link[1]}
                            </Link>
                          )}
                          <span className="text-xs text-gray-400">
                            {timeAgo(notification.created_at)}
                          </span>
                        </div>
                      </div>
                      <div className="flex items-center flex-shrink-0 max-md:-mt-3 max-md:-mr-4">
                        {!notification.is_read && <span className="w-2 h-2 bg-blue-500 rounded-full"></span>}
                        <button
                          type="button"
                          onClick={() => deleteMutation.mutate(notification.id)}
                          aria-label="Delete notification"
                          className="p-1 md:ml-2 max-md:w-11 max-md:h-11 inline-flex items-center justify-center text-gray-400 hover:text-red-400 md:opacity-0 md:group-hover:opacity-100 focus-visible:opacity-100 transition-opacity"
                          title="Delete notification"
                        >
                          <X size={16} aria-hidden="true" />
                        </button>
                      </div>
                    </div>
                  </div>
                )
              })
            )}
            {notifications.length > 0 && hasMore && (
              <button
                type="button"
                onClick={() => { setIsMoreMissing(false); setShown(Math.min(MOST, shown + MORE)) }}
                disabled={isPlaceholderData}
                className="w-full min-h-[44px] text-sm text-wow-gold hover:underline disabled:opacity-50"
              >
                {isPlaceholderData ? 'Loading...' : isMoreMissing ? "We couldn't load more. Try again" : 'Show More'}
              </button>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
