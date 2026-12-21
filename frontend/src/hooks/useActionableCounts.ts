import { useQuery } from '@tanstack/react-query'
import {
  ordersApi,
  adminApi,
  boosterApplicationsApi,
} from '../services/api'
import { useAuth } from '../context/AuthContext'
import { hasRole } from '../services/api/auth'

interface ActionableCounts {
  pendingOrders: number
  openApplications: number
  unpaidBoosters: number
}

export function useActionableCounts(): ActionableCounts {
  const { user, isAuthenticated } = useAuth()
  const isAdmin = isAuthenticated && user && hasRole(user, 'admin')

  const { data: pendingOrdersData } = useQuery({
    queryKey: ['admin-pending-orders'],
    queryFn: () => ordersApi.list({ status: 'pending' }),
    staleTime: 30_000,
    refetchInterval: 10_000,
    enabled: !!isAdmin,
  })

  const { data: appStatsData } = useQuery({
    queryKey: ['admin-application-stats'],
    queryFn: () => boosterApplicationsApi.getStats(),
    staleTime: 30_000,
    refetchInterval: 10_000,
    enabled: !!isAdmin,
  })

  const { data: earningsData } = useQuery({
    queryKey: ['admin-booster-earnings'],
    queryFn: () => adminApi.getBoosterEarnings(),
    staleTime: 30_000,
    refetchInterval: 10_000,
    enabled: !!isAdmin,
  })

  const pendingOrders = pendingOrdersData?.data?.orders?.length ?? 0
  const openApplications = appStatsData?.data?.pending ?? 0
  const unpaidBoosters = (earningsData?.data?.booster_totals ?? [])
    .filter((b: { total_unpaid: number; pending_payout?: number }) => b.total_unpaid > 0 || (b.pending_payout ?? 0) > 0).length

  return { pendingOrders, openApplications, unpaidBoosters }
}
