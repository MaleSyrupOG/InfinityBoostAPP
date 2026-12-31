import { useQuery } from '@tanstack/react-query'
import { QUERY_KEYS } from '../constants/queryKeys'
import { raidsApi } from '../services/api'
import { REGION_LABELS, type Region } from '../types/region'
import { formatMoment } from '../utils/format'

/** When the next run of a raid is in a region, in words, or that there is none yet. Undefined while it is not known: a list that could not be
 *  read is not an empty one. `raidId`: only the runs of this one are asked for. */
export function useNextRuns(region: Region, isAsked: boolean, raidId?: string): (raidId: string) => string | undefined {
  const { data } = useQuery({ queryKey: QUERY_KEYS.raidRuns(raidId), queryFn: () => raidsApi.list(raidId), enabled: isAsked, staleTime: 30_000 })
  return (id) => {
    if (!data) return undefined
    const next = data.data.find((run) => run.service.id === id && run.region === region)  // the API gives the next one first
    return next ? `Next run: ${formatMoment(next.start_at)}` : `No run in ${REGION_LABELS[region]} yet`
  }
}
