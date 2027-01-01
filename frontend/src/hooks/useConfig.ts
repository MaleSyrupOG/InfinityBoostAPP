import { useQuery } from '@tanstack/react-query'
import { api } from '../services/api'
import { formatPercent } from '../utils/format'
import { nameOfKey } from '../utils/wow-constants'

interface PublicConfig {
  booster_earnings_rate: number
  /** What an advertiser earns in each tier, from the lowest. */
  advertiser_rates?: { tier: string; name: string; rate_display: string; how_to_reach: string }[]
  /** Which orders count for a tier and for a milestone, in words. */
  what_counts?: string
  /** What the code of a friend gives, in words. Null while the reward is off. */
  friend_reward?: string | null
}

const FALLBACK_EARNINGS_RATE = 0.65

function usePublicConfig(): PublicConfig | undefined {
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

  return data
}

export function useBoosterEarningsRate(): number {
  return usePublicConfig()?.booster_earnings_rate ?? FALLBACK_EARNINGS_RATE
}

/** The same for who reads it before they are one: "65%". Nothing until the API says it. */
export function useBoosterShare(): string | null {
  const rate = usePublicConfig()?.booster_earnings_rate
  return rate ? formatPercent(rate * 100) : null
}

/** Empty until the API says them: a page never guesses what somebody will earn. */
export function useAdvertiserRates() {
  return usePublicConfig()?.advertiser_rates ?? []
}

/** How a tier of an advertiser is called: by the name that its settings give it, as its advertisers read it. By its key until the API says it, and if it
 *  is off. */
export function useAdvertiserTierName(): (tier: string) => string {
  const rates = useAdvertiserRates()
  return (tier) => rates.find((one) => one.tier === tier)?.name ?? nameOfKey(tier)
}

/** Which orders count for a tier and for a milestone, in the words of the API and as a sentence, which can go on with `more`. Nothing until it
 *  says it. */
export function useWhatCounts(more = ''): string | null {
  const says = usePublicConfig()?.what_counts
  return says ? `${says}${more && ` ${more}`}.` : null
}

/** What the code of a friend gives now, in the words of the API. Nothing while it is off, or until the API says it. */
export function useFriendReward(): string | null {
  return usePublicConfig()?.friend_reward ?? null
}

/** Can somebody use the code of a friend now? Yes until the API says that the reward is off: it checks each code. */
export function useFriendCodesTaken(): boolean {
  return usePublicConfig()?.friend_reward !== null
}

export function calculatePayout(totalGold: number, rate: number, boosters: number = 1): number {
  return Math.floor((totalGold * rate) / boosters)
}
