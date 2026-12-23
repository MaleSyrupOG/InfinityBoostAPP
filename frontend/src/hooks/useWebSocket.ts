import { useEffect, useRef, useCallback, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { refreshPayouts } from '../utils/payouts'

interface WebSocketMessage {
  type: 'order_update' | 'new_order' | 'progress_update' | 'booster_assigned'
    | 'order_completed' | 'rolling_update' | 'step_update' | 'notification'
    | 'milestone' | 'sla_alert' | 'payout_update' | 'team_update'
  data: {
    reassigned?: boolean
    invitation_only?: boolean
    order_id?: string
    order_number?: string
    message?: string
    progress_percent?: number
    booster_name?: string
    booster_id?: string
    step?: string
    step_name?: string
    notification_type?: string
    title?: string
    id?: string
    created_at?: string
    service_name?: string
    payout_amount?: number
    invitation_expires_at?: string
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

export interface Notification {
  id: string
  type: 'info' | 'success' | 'warning'
  title: string
  message: string
  timestamp: Date
}

const MAX_RECONNECT_ATTEMPTS = 20

export function useOrderWebSocket() {
  const queryClient = useQueryClient()
  const wsRef = useRef<WebSocket | null>(null)
  const reconnectTimeoutRef = useRef<ReturnType<typeof setTimeout>>(undefined)
  const reconnectAttemptsRef = useRef(0)
  const [notifications, setNotifications] = useState<Notification[]>([])
  const [isConnected, setIsConnected] = useState(false)

  const addNotification = useCallback((type: Notification['type'], title: string, message: string) => {
    const notification: Notification = {
      id: `${Date.now()}-${Math.random()}`,
      type,
      title,
      message,
      timestamp: new Date()
    }
    setNotifications(prev => [notification, ...prev].slice(0, 10))
  }, [])

  const clearNotification = useCallback((id: string) => {
    setNotifications(prev => prev.filter(n => n.id !== id))
  }, [])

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
      setIsConnected(true)
      // Reset reconnect counter on successful connection
      const wasReconnect = reconnectAttemptsRef.current > 0
      reconnectAttemptsRef.current = 0
      // Reconcile missed updates on reconnect by invalidating all order-related queries
      if (wasReconnect) {
        queryClient.invalidateQueries({ queryKey: ['booster-orders'] })
        void refreshPayouts(queryClient)
        queryClient.invalidateQueries({ queryKey: ['orders'] })
        queryClient.invalidateQueries({ queryKey: ['my-orders'] })
        queryClient.invalidateQueries({ queryKey: ['tracking'] })
        queryClient.invalidateQueries({ queryKey: ['eta'] })
        queryClient.invalidateQueries({ queryKey: ['order-history'] })
        queryClient.invalidateQueries({ queryKey: ['admin-orders'] })
        queryClient.invalidateQueries({ queryKey: ['admin-stats'] })
        queryClient.invalidateQueries({ queryKey: ['rolling-orders'] })
        queryClient.invalidateQueries({ queryKey: ['order'] })
      }
    }

    ws.onmessage = (event) => {
      try {
        const message: WebSocketMessage = JSON.parse(event.data)

        switch (message.type) {
          case 'team_update':
            void queryClient.invalidateQueries({ queryKey: ['order-lookup', message.data.order_id] })
            if (message.data.invitation_only) {
              void queryClient.invalidateQueries({ queryKey: ['team', message.data.order_id] })
              void queryClient.invalidateQueries({ queryKey: ['orders', 'assigned'] })
              break
            }
            for (const key of ['team', 'orders', 'booster-orders', 'admin-orders', 'order', 'tracking', 'booster-earnings', 'admin-payout-queue', 'admin-booster-earnings']) {
              void queryClient.invalidateQueries({ queryKey: [key] })
            }
            break

          case 'payout_update':
            void refreshPayouts(queryClient)
            break

          case 'order_update':
            queryClient.invalidateQueries({ queryKey: ['admin-payout-queue'] })
            if (message.data.reassigned) {
              toast.info(`Order ${message.data.order_number} has been reassigned to another booster.`)
            }
            queryClient.invalidateQueries({ queryKey: ['booster-orders'] })
            queryClient.invalidateQueries({ queryKey: ['booster-earnings'] })
            queryClient.invalidateQueries({ queryKey: ['admin-booster-earnings'] })
            queryClient.invalidateQueries({ queryKey: ['order-lookup'] })
            queryClient.invalidateQueries({ queryKey: ['admin-transaction-stats'] })
            queryClient.invalidateQueries({ queryKey: ['admin-transactions'] })
            queryClient.invalidateQueries({ queryKey: ['orders'] })
            queryClient.invalidateQueries({ queryKey: ['my-orders'] })
            queryClient.invalidateQueries({ queryKey: ['admin-orders'] })
            queryClient.invalidateQueries({ queryKey: ['admin-stats'] })
            queryClient.invalidateQueries({ queryKey: ['rolling-orders'] })
            queryClient.invalidateQueries({ queryKey: ['tracking'] })
            queryClient.invalidateQueries({ queryKey: ['order-history'] })
            queryClient.invalidateQueries({ queryKey: ['order'] })
            break

          case 'rolling_update':
            void queryClient.invalidateQueries({ queryKey: ['order-lookup', message.data.order_id] })
            void queryClient.invalidateQueries({ queryKey: ['admin-orders'] })
            void queryClient.invalidateQueries({ queryKey: ['orders', 'assigned'] })
            queryClient.invalidateQueries({ queryKey: ['rolling-orders'] })
            queryClient.invalidateQueries({ queryKey: ['booster-orders'] })
            queryClient.invalidateQueries({ queryKey: ['rolls'] })
            break

          case 'new_order':
            queryClient.invalidateQueries({ queryKey: ['orders'] })
            queryClient.invalidateQueries({ queryKey: ['admin-orders'] })
            queryClient.invalidateQueries({ queryKey: ['admin-stats'] })
            addNotification('info', 'New Order', `Order ${message.data.order_number} has been created`)
            break

          case 'progress_update':
            queryClient.invalidateQueries({ queryKey: ['order-progress', message.data.order_id] })
            queryClient.invalidateQueries({ queryKey: ['order', message.data.order_id] })
            addNotification(
              'info',
              'Progress Update',
              `${message.data.booster_name}: ${message.data.message}${message.data.progress_percent ? ` (${message.data.progress_percent}%)` : ''}`
            )
            break

          case 'booster_assigned':
            queryClient.invalidateQueries({ queryKey: ['orders'] })
            queryClient.invalidateQueries({ queryKey: ['my-orders'] })
            queryClient.invalidateQueries({ queryKey: ['rolling-orders'] })
            queryClient.invalidateQueries({ queryKey: ['rolls'] })
            addNotification(
              'success',
              'Order Assigned',
              `You've been assigned order ${message.data.order_number}! Review and accept within 30 minutes.`
            )
            break

          case 'order_completed':
            queryClient.invalidateQueries({ queryKey: ['orders'] })
            queryClient.invalidateQueries({ queryKey: ['my-orders'] })
            queryClient.invalidateQueries({ queryKey: ['admin-stats'] })
            addNotification(
              'success',
              'Order Completed',
              `Order ${message.data.order_number} has been completed!`
            )
            break

          case 'step_update':
            queryClient.invalidateQueries({ queryKey: ['admin-orders'] })
            queryClient.invalidateQueries({ queryKey: ['tracking', message.data.order_id] })
            queryClient.invalidateQueries({ queryKey: ['eta', message.data.order_id] })
            queryClient.invalidateQueries({ queryKey: ['order-history', message.data.order_id] })
            queryClient.invalidateQueries({ queryKey: ['order', message.data.order_id] })
            if (message.data.step_name) {
              addNotification('info', 'Progress Update',
                `Order ${message.data.order_number}: ${message.data.step_name}`)
            }
            break

          case 'milestone': {
            queryClient.invalidateQueries({ queryKey: ['customer-milestones'] })
            queryClient.invalidateQueries({ queryKey: ['notifications'] })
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
            queryClient.invalidateQueries({ queryKey: ['sla-active'] })
            const alertLevel = message.data.alert_status === 'breached' ? 'error' :
              message.data.alert_status === 'critical' ? 'error' : 'warning'
            const pct = message.data.percentage ? ` at ${message.data.percentage.toFixed(0)}%` : ''
            const over = message.data.minutes_over ? ` (${message.data.minutes_over} min over)` : ''
            if (alertLevel === 'error') {
              toast.error(`SLA ${message.data.alert_status?.toUpperCase()}: Order #${message.data.order_number}`, {
                description: `${message.data.breach_type}${pct}${over}`,
                duration: 8000,
              })
            } else {
              toast.warning(`SLA Warning: Order #${message.data.order_number}`, {
                description: `${message.data.breach_type}${pct}`,
                duration: 6000,
              })
            }
            addNotification(
              'warning',
              `SLA ${message.data.alert_status?.toUpperCase() || 'Alert'}`,
              `Order #${message.data.order_number}: ${message.data.breach_type}${pct}${over}`
            )
            break
          }

          case 'notification': {
            queryClient.invalidateQueries({ queryKey: ['notifications'] })
            if (message.data.title && message.data.message) {
              const nt = message.data.notification_type
              const severity: Notification['type'] =
                nt === 'order_cancelled' ? 'warning' :
                nt === 'order_completed' || nt === 'payment_received' || nt === 'order_confirmed' || nt === 'booster_assigned' ? 'success' :
                'info'
              addNotification(severity, message.data.title, message.data.message)
            }
            break
          }
        }
      } catch (err) {
        console.error('Failed to parse WebSocket message:', err)
      }
    }

    ws.onclose = () => {
      setIsConnected(false)
      // Only reconnect if user is still authenticated
      const currentToken = localStorage.getItem('token')
      if (currentToken && reconnectAttemptsRef.current < MAX_RECONNECT_ATTEMPTS) {
        const delay = Math.min(1000 * Math.pow(2, reconnectAttemptsRef.current), 30000)
        reconnectAttemptsRef.current += 1
        reconnectTimeoutRef.current = setTimeout(() => {
          connectRef.current()
        }, delay)
      }
    }

    ws.onerror = (error) => {
      console.error('WebSocket error:', error)
      ws.close()
    }

    wsRef.current = ws
  }, [queryClient, addNotification])

  // Keep ref current after each render
  connectRef.current = connect

  useEffect(() => {
    connectRef.current()

    return () => {
      if (reconnectTimeoutRef.current) {
        clearTimeout(reconnectTimeoutRef.current)
      }
      if (wsRef.current) {
        wsRef.current.close()
      }
    }
  }, [])

  return {
    socket: wsRef.current,
    isConnected,
    notifications,
    clearNotification
  }
}
