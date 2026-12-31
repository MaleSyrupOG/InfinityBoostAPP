import { useEffect, useRef, useCallback, useState } from 'react'
import { focusManager, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router'
import { toast } from 'sonner'
import { useAuth } from '../context/AuthContext'
import { hasRole } from '../services/api/auth'
import { dismissAssigned, dismissInvitation, showAssigned, showInvitation, showLead, showNotice } from '../utils/liveNotices'
import { BALANCE_KEYS } from '../utils/balance'
import { createLiveRefresh } from '../utils/liveRefresh'
import { ADVERTISER_KEYS } from '../utils/handOver'
import { PAYOUT_KEYS } from '../utils/payouts'
import { counted, formatPercent, showTimes } from '../utils/format'
import { ROUTES } from '../constants/routes'

interface WebSocketMessage {
  /** `connected`: the server took this page. Until it says so it can still close it. */
  type: 'connected' | 'order_update' | 'new_order' | 'booster_assigned' | 'rolling_update'
    | 'step_update' | 'notification' | 'milestone' | 'sla_alert'
    | 'payout_update' | 'balance_update' | 'team_update' | 'team_invitation' | 'team_lead' | 'screenshots_update'
    | 'progress_update' | 'raid_update'
  data: {
    reassigned?: boolean
    invitation_only?: boolean
    /** In `team_update`: the invitation that nobody can answer any more. */
    ended_invitation?: string
    invitation_id?: string
    invited_by?: string
    role?: string
    required_boosters?: number
    /** In `team_lead`: how many boosters the team still needs. */
    missing?: number
    order_id?: string
    order_number?: string
    /** In `raid_update`: which run changed. */
    run_number?: number
    /** The order's, in `order_update`. Many senders leave it out. */
    status?: string
    message?: string
    booster_name?: string
    booster_id?: string
    step?: string
    step_name?: string
    notification_type?: string
    title?: string
    /** The order in `new_order` and `order_update`, the notification itself in `notification`. */
    id?: string
    /** How many orders a file created. That `new_order` comes once and says no more. */
    imported?: number
    created_at?: string
    service_name?: string
    payout_amount?: number
    invitation_expires_at?: string | null
    // Milestone fields
    milestone?: string
    label?: string
    icon?: string
    reward_type?: string
    reward_value?: number
    description?: string
    // SLA alert fields
    breach_type?: string
    alert_status?: string
    percentage?: number
    minutes_over?: number
  }
}

/** A page that is not connected asks again after a second, then after two, four... and once a minute in the end. Up to half of it sooner,
 *  each page by chance: after a restart of the server all of them come back, and it has no room for all of them at the same moment. */
const LONGEST_WAIT_MS = 60_000
/** The server does not take the token of this page: it is over, and it is renewed, or they signed out everywhere, and the page forgets them. */
const SIGN_IN_AGAIN = 4001
/** And it reads by itself this often what the messages would have refreshed. */
const READ_ALONE_MS = 60_000

/** Whoever has one of these receives the messages of every order, not only of their own. */
const STAFF_ROLES = ['admin', 'booster', 'advertiser']

/** The count and the list of the bell. */
const BELL_KEYS = [['notifications-unread-count'], ['notifications']] as const

/** Everything that a message can refresh: a message cannot name a query that is not here. When a connection that was lost comes
 *  back all of it is read again, because nobody knows which messages did not arrive. */
const LIVE_KEYS = [
  ...PAYOUT_KEYS, ...BALANCE_KEYS, ...BELL_KEYS, ...ADVERTISER_KEYS, ['raid-crew'], ['raid-run'], ['raid-seat'], ['raid-runs'], ['booster-raids'], ['admin-raid-runs'],
  ['orders'], ['my-orders'], ['admin-stats'], ['rolling-orders'], ['rolls'], ['booster-orders'], ['order-lookup'], ['order-history'],
  ['order-progress'], ['tracking'], ['eta'], ['team'], ['screenshots'], ['customer-milestones'], ['sla-active'],
] as const
type LiveKey = readonly [(typeof LIVE_KEYS)[number][0], ...unknown[]]

export function useOrderWebSocket() {
  const queryClient = useQueryClient()
  const { user, refreshUser } = useAuth()
  const userId = user?.id
  const navigate = useNavigate()
  // The connection outlives many renders, and its messages need the values of the last one.
  const latest = useRef({ user, navigate })
  latest.current = { user, navigate }
  const [live] = useState(() => createLiveRefresh<LiveKey>(queryClient))
  const wsRef = useRef<WebSocket | null>(null)
  const reconnectTimeoutRef = useRef<ReturnType<typeof setTimeout>>(undefined)
  const reconnectAttemptsRef = useRef(0)
  const [isConnected, setIsConnected] = useState(false)

  // Stable ref for reconnection — declared before connect so the closure can reference it
  const connectRef = useRef<() => void>(() => {})

  const connect = useCallback(() => {
    const token = localStorage.getItem('token')
    // Don't open WebSocket for unauthenticated visitors
    if (!token) return

    const wsUrl = import.meta.env.VITE_WS_URL || 'ws://localhost:8000'
    const url = `${wsUrl}/ws/orders`

    const ws = new WebSocket(url)

    ws.onopen = () => {
      // Authenticate by sending token as first message instead of in the URL
      // This prevents token exposure in proxy logs, Cloudflare logs, and browser history
      if (token) {
        ws.send(JSON.stringify({ type: 'auth', token }))
      }
    }

    ws.onmessage = (event) => {
      try {
        const message: WebSocketMessage = JSON.parse(event.data)

        switch (message.type) {
          case 'connected': {
            setIsConnected(true)
            const wasReconnect = reconnectAttemptsRef.current > 0
            reconnectAttemptsRef.current = 0
            if (wasReconnect) live.refresh(...LIVE_KEYS)
            break
          }

          case 'team_update':
            if (message.data.ended_invitation) dismissInvitation(message.data.ended_invitation)
            live.refresh(['order-lookup', message.data.order_id])
            if (message.data.invitation_only) {
              live.refresh(['team', message.data.order_id])
              live.refresh(['orders', 'assigned'])
              break
            }
            for (const key of ['team', 'orders', 'booster-orders', 'admin-orders', 'order', 'tracking', 'screenshots', 'booster-earnings', 'admin-owed', 'admin-payout-queue', 'admin-booster-earnings'] as const) {
              live.refresh([key])
            }
            break

          case 'team_invitation':
            live.refresh(['orders', 'assigned'], ...BELL_KEYS)
            showInvitation(message.data, () => latest.current.navigate(ROUTES.boosterOrders))
            break

          case 'team_lead':
            live.refresh(['booster-orders'], ...BELL_KEYS)
            showLead(message.data, () => latest.current.navigate(ROUTES.boosterOrders))
            break

          case 'screenshots_update':
            live.refresh(['screenshots', message.data.order_id])
            live.refresh(['my-orders'])  // it says how many there are
            break

          // A booster wrote how it goes. The customer also gets it as a `notification`.
          case 'progress_update':
            live.refresh(['order-progress', message.data.order_id])
            break

          // Somebody signed up for a raid run, was answered or left it, or an admin changed it.
          case 'raid_update':
            live.refresh(['raid-crew', String(message.data.run_number)], ['raid-run', String(message.data.run_number)], ['raid-seat', String(message.data.run_number)])
            // What a seat says of its run, on the page of its order, in My Orders and for the admins
            live.refresh(['order-lookup'], ['orders'], ['my-orders'], ['admin-orders'], ['order'])
            live.refresh(['raid-runs'], ['booster-raids'], ['admin-raid-runs'])
            break

          case 'payout_update':
            live.refresh(...PAYOUT_KEYS)
            break

          // An order used some, or gave it back: here, in another page or in Discord.
          case 'balance_update':
            live.refresh(...BALANCE_KEYS)
            break

          case 'order_update': {
            const orderId = message.data.order_id ?? message.data.id
            live.refresh(['admin-payout-queue'])
            // Only a confirmed order waits for its winner, and every roll that closes says so right
            // after the pop-up. Any other change ends the wait; an admin's comes without a status.
            // Whoever loses it is told with a `notification`, which stays in their bell.
            if (orderId && (message.data.reassigned || message.data.status !== 'confirmed')) dismissAssigned(orderId)
            live.refresh(['booster-orders'])
            live.refresh(['booster-earnings'])
            live.refresh(['admin-booster-earnings'])
            live.refresh(['order-lookup'])
            live.refresh(['admin-transaction-stats'])
            live.refresh(['admin-transactions'])
            live.refresh(['orders'])
            live.refresh(['my-orders'])
            live.refresh(['admin-orders'])
            live.refresh(['admin-stats'])
            live.refresh(['rolling-orders'])
            live.refresh(['tracking'])
            live.refresh(['order-history'])
            live.refresh(['order'])
            live.refresh(...ADVERTISER_KEYS)
            break
          }

          case 'rolling_update':
            live.refresh(['order-lookup', message.data.order_id])
            live.refresh(['admin-orders'])
            live.refresh(['orders', 'assigned'])
            live.refresh(['rolling-orders'])
            live.refresh(['booster-orders'])
            live.refresh(['rolls'])
            break

          case 'new_order':
            live.refresh(['orders'])
            live.refresh(['admin-orders'])
            live.refresh(['admin-stats'])
            if (hasRole(latest.current.user, 'admin')) {
              const { imported } = message.data
              if (imported) {
                showNotice('info', 'New Orders', `${counted(imported, 'order has', 'orders have')} been imported`)
              } else {
                showNotice('info', 'New Order', `Order ${message.data.order_number} has been created`,
                  message.data.order_id ?? message.data.id)
              }
            }
            break

          case 'booster_assigned':
            live.refresh(['orders'])
            live.refresh(['my-orders'])
            live.refresh(['rolling-orders'])
            live.refresh(['rolls'])
            showAssigned(message.data, () => latest.current.navigate(ROUTES.boosterOrders))
            break

          case 'step_update':
            live.refresh(['order-lookup', message.data.order_id])
            live.refresh(['admin-orders'])
            live.refresh(['tracking', message.data.order_id])
            live.refresh(['eta', message.data.order_id])
            live.refresh(['order-history', message.data.order_id])
            live.refresh(['order', message.data.order_id])
            if (message.data.step_name && !STAFF_ROLES.some(role => hasRole(latest.current.user, role))) {
              showNotice('info', 'Progress Update', `Order ${message.data.order_number}: ${message.data.step_name}`,
                message.data.order_id)
            }
            break

          case 'milestone': {
            live.refresh(['customer-milestones'])
            live.refreshTwice(...BELL_KEYS, ...BALANCE_KEYS)
            const milestoneLabel = message.data.label || 'Milestone'
            const milestoneIcon = message.data.icon || ''
            const milestoneDesc = message.data.description || 'You achieved a milestone!'
            const isGoldReward = message.data.reward_type === 'bonus_gold'
            toast.success(`${milestoneIcon} ${milestoneLabel}`, {
              description: milestoneDesc,
              style: {
                borderLeft: `4px solid ${isGoldReward ? '#FFD700' : '#22c55e'}`,
              },
              duration: 6000,
            })
            break
          }

          case 'sla_alert': {
            live.refresh(['sla-active'])
            const alertLevel = message.data.alert_status === 'breached' ? 'error' :
              message.data.alert_status === 'critical' ? 'error' : 'warning'
            const pct = message.data.percentage ? ` at ${formatPercent(Math.round(message.data.percentage))}` : ''
            const over = message.data.minutes_over ? ` (${message.data.minutes_over} min over)` : ''
            if (alertLevel === 'error') {
              showNotice('error', `SLA ${message.data.alert_status?.toUpperCase()}: Order #${message.data.order_number}`,
                `${message.data.breach_type}${pct}${over}`, message.data.order_id, 8000)
            } else {
              showNotice('warning', `SLA Warning: Order #${message.data.order_number}`,
                `${message.data.breach_type}${pct}`, message.data.order_id, 6000)
            }
            break
          }

          case 'notification': {
            live.refreshTwice(...BELL_KEYS)
            const nt = message.data.notification_type
            // Their `sla_alert` has already shown it: this is the copy for the bell.
            if (nt === 'sla_warning' || nt === 'sla_breach') break
            // Whoever was invited has nothing left to answer.
            if (nt === 'assignment_expired') dismissAssigned(message.data.order_id)
            if (message.data.title && message.data.message) {
              const severity =
                nt === 'order_cancelled' ? 'warning' :
                nt === 'order_completed' || nt === 'payment_received' || nt === 'order_confirmed' || nt === 'booster_assigned'
                || nt === 'referral_reward' ? 'success' :
                'info'
              // One order can give several of these when it ends. They are not its state: none takes the place of another.
              const given = nt === 'milestone_achieved' || nt === 'referral_reward'
              showNotice(severity, message.data.title, showTimes(message.data.message), given ? undefined : message.data.order_id)
            }
            break
          }
        }
      } catch (err) {
        console.error('Failed to parse WebSocket message:', err)
      }
    }

    ws.onclose = ({ code }) => {
      setIsConnected(false)
      if (code === SIGN_IN_AGAIN) void refreshUser()
      // Only reconnect if user is still authenticated
      const currentToken = localStorage.getItem('token')
      if (currentToken) {
        const longest = Math.min(1000 * Math.pow(2, reconnectAttemptsRef.current), LONGEST_WAIT_MS)
        reconnectAttemptsRef.current += 1
        reconnectTimeoutRef.current = setTimeout(() => {
          connectRef.current()
        }, longest * (0.5 + Math.random() / 2))
      }
    }

    ws.onerror = (error) => {
      console.error('WebSocket error:', error)
      ws.close()
    }

    wsRef.current = ws
  }, [live, refreshUser])

  // Keep ref current after each render
  connectRef.current = connect

  // One connection per open page and signed-in user: it starts and ends with them.
  useEffect(() => {
    if (!userId) return
    reconnectAttemptsRef.current = 0
    connectRef.current()

    return () => {
      clearTimeout(reconnectTimeoutRef.current)
      if (wsRef.current) {
        // Closed on purpose: its close event would open another one that nobody closes.
        wsRef.current.onclose = null
        wsRef.current.close()
        wsRef.current = null
      }
      setIsConnected(false)
      live.stop()
    }
  }, [live, userId])

  useEffect(() => {
    if (!userId || isConnected) return
    // Not in a tab that nobody looks at, like the queries that ask by themselves: that one reads as soon as somebody does
    let isLate = false
    const read = () => {
      isLate = !focusManager.isFocused()
      if (!isLate) live.refresh(...LIVE_KEYS)
    }
    const timer = setInterval(read, READ_ALONE_MS)
    const stopWatching = focusManager.subscribe(() => { if (isLate) read() })
    return () => {
      clearInterval(timer)
      stopWatching()
    }
  }, [live, userId, isConnected])

  return { isConnected }
}
