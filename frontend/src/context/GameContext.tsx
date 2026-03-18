import { createContext, useContext, useState, useEffect, type ReactNode } from 'react'
import { useQuery } from '@tanstack/react-query'
import { gamesApi } from '../services/api'
import type { Game } from '../services/api/games'

interface GameContextValue {
  games: Game[]
  selectedGameId: string | null
  selectedGame: Game | null
  setSelectedGameId: (id: string | null) => void
  currencySymbol: string
  isLoading: boolean
}

const GameContext = createContext<GameContextValue>({
  games: [],
  selectedGameId: null,
  selectedGame: null,
  setSelectedGameId: () => {},
  currencySymbol: 'g',
  isLoading: true,
})

export function GameProvider({ children }: { children: ReactNode }) {
  const [selectedGameId, setSelectedGameIdState] = useState<string | null>(() => {
    return localStorage.getItem('selectedGameId')
  })

  const { data: gamesResponse, isLoading } = useQuery({
    queryKey: ['games'],
    queryFn: () => gamesApi.list(),
    staleTime: 60 * 60 * 1000, // 1 hour
  })

  const games: Game[] = gamesResponse?.data ?? []

  // Auto-select first game if none selected or if stored ID is stale
  useEffect(() => {
    if (!isLoading && games.length > 0) {
      const found = games.find((g) => g.id === selectedGameId)
      if (!found) {
        const first = games[0]
        setSelectedGameIdState(first.id)
        localStorage.setItem('selectedGameId', first.id)
      }
    }
  }, [isLoading, games, selectedGameId])

  const setSelectedGameId = (id: string | null) => {
    setSelectedGameIdState(id)
    if (id) {
      localStorage.setItem('selectedGameId', id)
    } else {
      localStorage.removeItem('selectedGameId')
    }
  }

  const selectedGame = games.find((g) => g.id === selectedGameId) ?? null
  const currencySymbol = selectedGame?.currency_name?.charAt(0).toLowerCase() || 'g'

  return (
    <GameContext.Provider value={{ games, selectedGameId, selectedGame, setSelectedGameId, currencySymbol, isLoading }}>
      {children}
    </GameContext.Provider>
  )
}

export function useGame() {
  return useContext(GameContext)
}
