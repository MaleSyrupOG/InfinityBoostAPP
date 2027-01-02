import { useQuery } from '@tanstack/react-query'
import {
  ordersApi,
  adminApi,
  boosterApplicationsApi,
  advertiserApplicationsApi,
  operationsApi,
} from '../services/api'
import { useAuth } from '../context/AuthContext'
import { useAskEvery } from '../context/WebSocketContext'
import { hasPermission } from '../services/api/auth'
import { QUERY_KEYS } from '../constants/queryKeys'

interface ActionableCounts {
  pendingOrders: number
  openDisputes: number
  openApplications: number
  unpaidBoosters: number
  unpaidAdvertisers: number
  /** Unpaid orders whose customer does not know which character to pay. */
  ordersWithoutReceiver: number
}

export function useActionableCounts(): ActionableCounts {
  const { user, isAuthenticated } = useAuth()
  // Only what the account can read: the API refuses the rest.
  const can = (permission: string) => isAuthenticated && hasPermission(user, permission)

  const { data: pendingOrdersData } = useQuery({
    queryKey: ['admin-pending-orders'],
    queryFn: () => ordersApi.list({ status: 'pending' }),
    staleTime: 30_000,
    refetchInterval: useAskEvery(10_000),
    enabled: can('MANAGE_ORDERS'),
  })

  const { data: disputeStatsData } = useQuery({
    queryKey: QUERY_KEYS.disputeStats,
    queryFn: () => operationsApi.getDisputeStats(),
    staleTime: 30_000,
    refetchInterval: 60_000,
    enabled: can('MANAGE_ORDERS'),
  })

  const { data: appStatsData } = useQuery({
    queryKey: ['admin-application-stats'],
    queryFn: () => boosterApplicationsApi.getStats(),
    staleTime: 30_000,
    refetchInterval: 10_000,
    enabled: can('MANAGE_RECRUITMENT'),
  })

  const { data: advertiserAppStatsData } = useQuery({
    queryKey: QUERY_KEYS.adminAdvertiserApplicationStats,
    queryFn: () => advertiserApplicationsApi.getStats(),
    staleTime: 30_000,
    refetchInterval: 10_000,
    enabled: can('MANAGE_RECRUITMENT'),
  })

  const { data: owedData } = useQuery({
    queryKey: QUERY_KEYS.owed,
    queryFn: () => adminApi.getOwed(),
    staleTime: 30_000,
    refetchInterval: 30_000,
    enabled: can('MANAGE_PAYMENTS'),
  })

  const { data: receiversData } = useQuery({
    queryKey: QUERY_KEYS.goldReceivers,
    queryFn: () => adminApi.getGoldReceivers(),
    staleTime: 30_000,
    refetchInterval: 60_000,
    enabled: can('MANAGE_PAYMENTS'),
  })

  const pendingOrders = pendingOrdersData?.data?.total ?? 0
  const openDisputes = disputeStatsData?.data?.open ?? 0
  const openApplications = (appStatsData?.data?.pending ?? 0) + (advertiserAppStatsData?.data?.pending ?? 0)
  const unpaidBoosters = owedData?.data?.boosters?.waiting.length ?? 0
  const unpaidAdvertisers = owedData?.data?.advertisers?.waiting.length ?? 0

  const ordersWithoutReceiver = (receiversData?.data?.missing ?? []).reduce((sum, { waiting }) => sum + waiting, 0)

  return { pendingOrders, openDisputes, openApplications, unpaidBoosters, unpaidAdvertisers, ordersWithoutReceiver }
}
