import { useEffect, useRef, useCallback, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'

interface WebSocketMessage {
  type: 'order_update' | 'new_order' | 'progress_update' | 'booster_assigned' | 'order_completed' | 'rolling_update'
  data: {
    order_id?: string
    order_number?: string
    message?: string
    progress_percent?: number
    booster_name?: string
  }
}

interface Notification {
  id: string
  type: 'info' | 'success' | 'warning'
  title: string
  message: string
  timestamp: Date
}

export function useOrderWebSocket() {
  const queryClient = useQueryClient()
  const wsRef = useRef<WebSocket | null>(null)
  const reconnectTimeoutRef = useRef<ReturnType<typeof setTimeout>>(undefined)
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

  const connect = useCallback(() => {
    const token = localStorage.getItem('token')
    const wsUrl = import.meta.env.VITE_WS_URL || 'ws://localhost:8000'
    const url = token ? `${wsUrl}/ws/orders?token=${token}` : `${wsUrl}/ws/orders`

    const ws = new WebSocket(url)

    ws.onopen = () => {
      console.log('WebSocket connected')
      setIsConnected(true)
    }

    ws.onmessage = (event) => {
      try {
        const message: WebSocketMessage = JSON.parse(event.data)

        switch (message.type) {
          case 'order_update':
            queryClient.invalidateQueries({ queryKey: ['orders'] })
            queryClient.invalidateQueries({ queryKey: ['my-orders'] })
            queryClient.invalidateQueries({ queryKey: ['admin-orders'] })
            queryClient.invalidateQueries({ queryKey: ['admin-stats'] })
            queryClient.invalidateQueries({ queryKey: ['rolling-orders'] })
            break

          case 'rolling_update':
            queryClient.invalidateQueries({ queryKey: ['rolling-orders'] })
            queryClient.invalidateQueries({ queryKey: ['booster-orders'] })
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
            addNotification(
              'success',
              'Booster Assigned',
              `${message.data.booster_name} has been assigned to order ${message.data.order_number}`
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
        }
      } catch (err) {
        console.error('Failed to parse WebSocket message:', err)
      }
    }

    ws.onclose = () => {
      console.log('WebSocket disconnected')
      setIsConnected(false)
      reconnectTimeoutRef.current = setTimeout(() => {
        connect()
      }, 5000)
    }

    ws.onerror = (error) => {
      console.error('WebSocket error:', error)
      ws.close()
    }

    wsRef.current = ws
  }, [queryClient, addNotification])

  useEffect(() => {
    connect()

    return () => {
      if (reconnectTimeoutRef.current) {
        clearTimeout(reconnectTimeoutRef.current)
      }
      if (wsRef.current) {
        wsRef.current.close()
      }
    }
  }, [connect])

  return {
    socket: wsRef.current,
    isConnected,
    notifications,
    clearNotification
  }
}
