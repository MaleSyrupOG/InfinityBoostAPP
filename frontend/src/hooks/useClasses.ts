import { useQuery } from '@tanstack/react-query'
import { api } from '../services/api'
import type { GameRole } from '../utils/wow-constants'

/** A class of the game. Its key is what is saved. */
export interface WowClass {
  key: string
  name: string
  armor: string
  specs: { key: string; name: string; role: GameRole }[]
}

/** The classes of the game. The only list is in the backend (app/wow_classes.py). Empty until it comes. */
export function useClasses(): WowClass[] {
  const { data } = useQuery({
    queryKey: ['classes'],
    queryFn: async () => (await api.get<WowClass[]>('/config/classes')).data,
    staleTime: Infinity,
  })
  return Array.isArray(data) ? data : []
}
