import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { AxiosResponse } from 'axios'
import { toast } from 'sonner'
import { crewApi, type RunCrew } from '../services/api'
import { QUERY_KEYS } from '../constants/queryKeys'
import { apiReason } from '../utils/apiError'

/** The boosters of a run, as whoever is signed in reads them. A live message refreshes it, and every 30 seconds it is read again. */
export function useRunCrew(number: string) {
  return useQuery({ queryKey: QUERY_KEYS.raidCrew(number), queryFn: () => crewApi.get(number), refetchInterval: 30_000 })
}

export type CrewChange = () => Promise<AxiosResponse<RunCrew>>

/** Something that somebody does with the boosters of a run. The answer is the run as it is now. If the API refuses it, the run is not the
 *  one of the page any more: it is read again, and the reason is said unless `isQuiet` says that the page shows it. */
export function useCrewChange(number: string, isQuiet = false) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (change: CrewChange) => change(),
    onSuccess: (answer) => {
      client.setQueryData(QUERY_KEYS.raidCrew(number), answer)
      for (const queryKey of [QUERY_KEYS.boosterRaids, QUERY_KEYS.adminRaidRuns()]) void client.invalidateQueries({ queryKey })
      // The page shows the answer in the next turn. A form that closes with it comes back to what is there now
      return new Promise<void>((done) => { setTimeout(done) })
    },
    onError: (error: unknown) => {
      void client.invalidateQueries({ queryKey: QUERY_KEYS.raidCrew(number) })
      if (!isQuiet) toast.error('Nothing was changed', { description: apiReason(error, 'Try again.') })
    },
  })
}
