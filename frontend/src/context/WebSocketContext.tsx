import { createContext, useContext, ReactNode } from 'react'
import { useOrderWebSocket, Notification } from '../hooks/useWebSocket'

interface WebSocketContextValue {
  isConnected: boolean
  notifications: Notification[]
  clearNotification: (id: string) => void
}

const WebSocketContext = createContext<WebSocketContextValue>({
  isConnected: false,
  notifications: [],
  clearNotification: () => {},
})

export function WebSocketProvider({ children }: { children: ReactNode }) {
  const ws = useOrderWebSocket()
  return (
    <WebSocketContext.Provider value={ws}>
      {children}
    </WebSocketContext.Provider>
  )
}

export function useWsStatus() {
  return useContext(WebSocketContext)
}
