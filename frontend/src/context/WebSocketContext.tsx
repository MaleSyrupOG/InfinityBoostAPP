import { createContext, useContext, ReactNode } from 'react'
import { useOrderWebSocket } from '../hooks/useWebSocket'

interface WebSocketContextValue {
  isConnected: boolean
  takenAt: number
}

const WebSocketContext = createContext<WebSocketContextValue>({
  isConnected: false,
  takenAt: 0,
})

/** How long an answer can be on its way. */
const ON_ITS_WAY_MS = 3000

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

/** How often a page asks by itself for what the live messages refresh: every `alone` milliseconds without them, and while they come once a minute,
 *  or every `live`, in case one does not arrive. What it read before they began to come can have changed without a message: that is asked again soon. */
export function useAskEvery(alone: number, live = 60_000) {
  const { isConnected, takenAt } = useWsStatus()
  return ({ state }: { state: { dataUpdatedAt: number } }) => (isConnected && state.dataUpdatedAt > takenAt + ON_ITS_WAY_MS ? live : alone)
}
