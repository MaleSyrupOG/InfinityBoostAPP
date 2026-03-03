import { useQuery } from '@tanstack/react-query'
import { api } from '../services/api'

interface PublicConfig {
  booster_earnings_rate: number
}

const FALLBACK_EARNINGS_RATE = 0.65

export function useBoosterEarningsRate(): number {
  const { data } = useQuery({
    queryKey: ['config'],
    queryFn: async () => {
      const resp = await api.get<PublicConfig>('/config')
      return resp.data
    },
    staleTime: 5 * 60 * 1000,
    gcTime: 30 * 60 * 1000,
    retry: 1,
  })

  return data?.booster_earnings_rate ?? FALLBACK_EARNINGS_RATE
}

export function calculatePayout(totalGold: number, rate: number, boosters: number = 1): number {
  return Math.floor((totalGold * rate) / boosters)
}
