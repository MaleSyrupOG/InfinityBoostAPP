import { useQuery } from '@tanstack/react-query'
import { crewApi, ordersApi } from '../../services/api'
import { QUERY_KEYS } from '../../constants/queryKeys'
import { ROUTES } from '../../constants/routes'
import { BOOSTER_PAGES } from '../../utils/panels'
import PanelSidebar, { type PanelMenuProps } from '../PanelSidebar'

export default function BoosterSidebar(props: PanelMenuProps) {
  const { data: rollingData } = useQuery({
    queryKey: ['rolling-orders'],
    queryFn: () => ordersApi.getActiveRolls(),
  })

  const { data: queueData } = useQuery({
    queryKey: ['orders', 'queue'],
    queryFn: () => ordersApi.getQueue(),
  })

  const { data: assignedData } = useQuery({
    queryKey: ['orders', 'assigned'],
    queryFn: () => ordersApi.getAssigned(),
  })

  const { data: raidsData } = useQuery({
    queryKey: QUERY_KEYS.boosterRaids,
    queryFn: () => crewApi.list(),
    refetchInterval: 30_000,
  })

  return (
    <PanelSidebar
      {...props}
      pages={BOOSTER_PAGES}
      badges={{
        // An order that has just opened for a roll can still be in the other list
        [ROUTES.boosterQueue]: new Set([...(rollingData?.data ?? []), ...(queueData?.data ?? [])].map(({ id }: { id: string }) => id)).size,
        [ROUTES.boosterOrders]: assignedData?.data?.length ?? 0,
        // Who waits for their answer, in the runs that they lead
        [ROUTES.boosterRaids]: (Array.isArray(raidsData?.data) ? raidsData.data : [])
          .reduce((sum, { is_leader, waiting }) => sum + (is_leader ? waiting ?? 0 : 0), 0),
      }}
    />
  )
}
