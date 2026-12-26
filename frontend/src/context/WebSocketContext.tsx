import { createContext, useContext, ReactNode } from 'react'
import { useOrderWebSocket } from '../hooks/useWebSocket'

interface WebSocketContextValue {
  isConnected: boolean
}

const WebSocketContext = createContext<WebSocketContextValue>({
  isConnected: false,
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
