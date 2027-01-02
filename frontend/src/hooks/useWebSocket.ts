import { useEffect, useRef, useCallback, useState } from 'react'
import { useQueryClient, type QueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router'
import { toast } from 'sonner'
import { useAuth } from '../context/AuthContext'
import { hasRole } from '../services/api/auth'
import type { ordersApi } from '../services/api'
import { dismissAssigned, dismissInvitation, showAssigned, showInvitation, showLead, showNotice } from '../utils/liveNotices'
import { BALANCE_KEYS } from '../utils/balance'
import { createLiveRefresh } from '../utils/liveRefresh'
import { ADVERTISER_KEYS } from '../utils/handOver'
import { PAYOUT_KEYS } from '../utils/payouts'
import { counted, showTimes } from '../utils/format'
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
    /** The order's, in `order_update` and `new_order`. Many senders leave it out. */
    status?: string
    /** What of everybody can have changed, in `order_update` and when a roll opens or closes: the words of LISTS. Without it nobody knows. */
    lists?: string[]
    /** In `order_update`, with `lists`: whoever hears it is in the order, or was until now. */
    yours?: boolean
    /** In `rolling_update`: somebody rolled, and there are so many. The round goes on. With `lists`, that roll also changed when it ends. */
    rolls?: number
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
    /** In `sla_alert`: "warning", "critical" or "breached". What it says is in `title` and `message`. */
    alert_status?: string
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
  ['orders'], ['my-orders'], ['admin-stats'], ['admin-pending-orders'], ['rolling-orders'], ['rolls'], ['booster-orders'], ['order-lookup'], ['order-history'],
  ['order-progress'], ['tracking'], ['eta'], ['team'], ['screenshots'], ['customer-milestones'], ['sla-active'],
] as const
type LiveKey = readonly [(typeof LIVE_KEYS)[number][0], ...unknown[]]

/** What each word of `lists` changes. A word that is not here is of a newer API. */
const LISTS: Record<string, readonly LiveKey[]> = {
  queue: [['orders', 'queue']],
  rolls: [['rolling-orders']],
  owed: [['admin-owed'], ['admin-payout-queue'], ['admin-booster-earnings'], ['admin-advertiser-earnings'], ['admin-advertiser-payments']],
}
const listed = (words: string[]) => words.flatMap(word => LISTS[word] ?? [])
/** The pages that have every order, which are of the admins: any change of any order is in them. */
const EVERY_ORDER: readonly LiveKey[] = [
  ['admin-orders'], ['admin-stats'], ['admin-pending-orders'], ['admin-transactions'], ['admin-transaction-stats'], ['admin-hand-overs'],
]
/** What is read of one order alone. */
const ONE_ORDER = ['order', 'order-history', 'order-lookup', 'tracking'] as const

/** Somebody rolled: in the list of the open rolls only their number changes, and it does not have to be read for that. But the first roll also brings
 *  the end near. False: the page has that one without any roll, or does not have it, and has to read the list. */
function countRolls(client: QueryClient, orderId: string, rolls: number): boolean {
  const queryKey = ['rolling-orders'], list = client.getQueryData<Awaited<ReturnType<typeof ordersApi.getActiveRolls>>>(queryKey)
  const known = list?.data.find(({ id }) => id === orderId)?.roll_count
  if (!list || !known) return false
  // One that comes later than the next one does not take it back. And the list is as old as it was
  if (known < rolls) {
    const data = list.data.map(one => (one.id === orderId ? { ...one, roll_count: rolls } : one))
    client.setQueryData(queryKey, { ...list, data }, { updatedAt: client.getQueryState(queryKey)?.dataUpdatedAt })
  }
  return true
}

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
  const [takenAt, setTakenAt] = useState(0)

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
            if (wasReconnect) live.refreshMissed(...LIVE_KEYS)
            else setTakenAt(Date.now())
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
            live.refresh(['order-lookup'], ['orders'], ['my-orders'], ['admin-orders'], ['admin-pending-orders'], ['order'])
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
            const { lists, yours } = message.data, orderId = message.data.order_id ?? message.data.id
            // Only a confirmed order waits for its winner, and every roll that closes says so right
            // after the pop-up. Any other change ends the wait; an admin's comes without a status.
            // Whoever loses it is told with a `notification`, which stays in their bell.
            if (orderId && (message.data.reassigned || message.data.status !== 'confirmed')) dismissAssigned(orderId)
            if (lists && !yours) {
              live.refreshShared(...listed(lists), ...EVERY_ORDER, ...ONE_ORDER.map(key => [key, orderId] as const))
              break
            }
            live.refresh(['admin-payout-queue'])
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
            live.refresh(['admin-pending-orders'])
            live.refresh(['rolling-orders'])
            live.refresh(['tracking'])
            live.refresh(['order-history'])
            live.refresh(['order'])
            live.refresh(...ADVERTISER_KEYS)
            break
          }

          case 'rolling_update': {
            const { order_id, rolls, lists } = message.data
            if (order_id && rolls !== undefined) {
              live.refresh(['rolls', order_id])
              const isOnScreen = !!queryClient.getQueryCache().find({ queryKey: ['rolls', order_id], type: 'active' })
              if (!countRolls(queryClient, order_id, rolls) || lists) (isOnScreen ? live.refresh : live.refreshShared)(['rolling-orders'])
              // An answer that is on its way can be from before it
              else if (queryClient.isFetching({ queryKey: ['rolling-orders'] })) live.refreshShared(['rolling-orders'])
              break
            }
            live.refresh(['order-lookup', order_id])
            live.refresh(['rolls'])
            if (lists) {
              live.refreshShared(...listed(lists), ['admin-orders'])
              break
            }
            live.refresh(['admin-orders'])
            live.refresh(['orders', 'assigned'])
            live.refresh(['rolling-orders'])
            live.refresh(['booster-orders'])
            break
          }

          case 'new_order':
            // Nobody can roll for it before it is paid. What a file brings is told once, and does not say how each one is
            if (!message.data.status || message.data.status === 'confirmed') live.refreshShared(['orders', 'queue'])
            live.refreshShared(['admin-orders'], ['admin-stats'], ['admin-pending-orders'])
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
            const { title, message: says, alert_status, order_id } = message.data
            if (title && says) showNotice(alert_status === 'breached' ? 'error' : 'warning', title, says, order_id, 8000)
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
    const timer = setInterval(() => live.refresh(...LIVE_KEYS), READ_ALONE_MS)
    return () => clearInterval(timer)
  }, [live, userId, isConnected])

  /** `takenAt`: when the server took this page, if it was the first time that it asked. Nobody told it what changed until then. */
  return { isConnected, takenAt }
}
