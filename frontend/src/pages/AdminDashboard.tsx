import { useState, useRef } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useAuth } from '../context/AuthContext'
import { ordersApi, adminApi, servicesApi, boosterApplicationsApi, advertiserApplicationsApi, marketingApi, analyticsApi, operationsApi, boosterPaymentsApi, advertiserPaymentsApi, Order, User, Service, CreateServiceData, BoosterApplication, AdvertiserApplication, AdminReview, BoosterShift, Dispute, SLAConfig, SLABreach, AdvertiserPayment } from '../services/api'
import { Navigate } from 'react-router-dom'

const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000'

const categoryOptions = [
  { value: 'MYTHIC_PLUS', label: 'Mythic+' },
  { value: 'RAID', label: 'Raids' },
  { value: 'PVP', label: 'PvP' },
  { value: 'LEVELING', label: 'Leveling' },
  { value: 'ACHIEVEMENT', label: 'Achievements' },
]

const statusConfig: Record<string, { label: string; color: string; bg: string }> = {
  pending: { label: 'Pending', color: 'text-yellow-400', bg: 'bg-yellow-400/20' },
  confirmed: { label: 'Confirmed', color: 'text-green-400', bg: 'bg-green-400/20' },
  rolling: { label: 'Rolling', color: 'text-purple-400', bg: 'bg-purple-400/20' },
  in_progress: { label: 'In Progress', color: 'text-blue-400', bg: 'bg-blue-400/20' },
  completed: { label: 'Completed', color: 'text-wow-gold', bg: 'bg-wow-gold/20' },
  cancelled: { label: 'Cancelled', color: 'text-red-400', bg: 'bg-red-400/20' },
}

// Check if order is a custom order (price TBD)
const isCustomOrder = (order: Order) => order.total_gold === 0

const formatGold = (amount: number) => amount.toLocaleString()

const formatOrderPrice = (order: Order) => {
  if (isCustomOrder(order)) {
    return 'Price TBD'
  }
  return `${formatGold(order.total_gold)}g`
}

interface Transaction {
  id: string
  order_id: string
  type: string
  gold_amount: number
  paid_by_discord_id: string | null
  paid_by_character: string | null
  paid_by_realm: string | null
  character_received: string
  realm_received: string
  payment_method: string | null
  confirmed_by_discord_id: string | null
  confirmed_by_discord_username: string | null
  confirmed_at: string | null
  notes: string | null
  created_at: string
  order_number: string | null
  service_name: string | null
}

function AdminDashboard() {
  const { user, isAuthenticated } = useAuth()
  const queryClient = useQueryClient()
  const [activeTab, setActiveTab] = useState<'orders' | 'users' | 'services' | 'transactions' | 'booster-pays' | 'advertiser-pays' | 'applications' | 'reviews' | 'analytics' | 'operations' | 'audit' | 'webhooks' | 'import' | 'stats'>('orders')
  const [analyticsDays, setAnalyticsDays] = useState(30)
  const [slaDays, setSLADays] = useState(30)
  const [disputeStatusFilter, setDisputeStatusFilter] = useState<string>('')
  const [selectedDispute, setSelectedDispute] = useState<Dispute | null>(null)
  const [isCreatingSLA, setIsCreatingSLA] = useState(false)
  const [editingSLAConfig, setEditingSLAConfig] = useState<SLAConfig | null>(null)
  const [statusFilter, setStatusFilter] = useState<string>('')
  const [selectedOrder, setSelectedOrder] = useState<Order | null>(null)
  const [editingService, setEditingService] = useState<Service | null>(null)
  const [isCreatingService, setIsCreatingService] = useState(false)
  const [payoutOrder, setPayoutOrder] = useState<any>(null)
  const [applicationStatusFilter, setApplicationStatusFilter] = useState<string>('')
  const [reviewingApplication, setReviewingApplication] = useState<BoosterApplication | null>(null)
  const [advertiserApplicationStatusFilter, setAdvertiserApplicationStatusFilter] = useState<string>('')
  const [reviewingAdvertiserApplication, setReviewingAdvertiserApplication] = useState<AdvertiserApplication | null>(null)
  const [assigningOrder, setAssigningOrder] = useState<Order | null>(null)
  const [userSearch, setUserSearch] = useState('')
  const [userRoleFilter, setUserRoleFilter] = useState<string>('')
  const [selectedUserForAction, setSelectedUserForAction] = useState<User | null>(null)
  const [showBanModal, setShowBanModal] = useState(false)
  const [banReason, setBanReason] = useState('')
  const [showServiceImport, setShowServiceImport] = useState(false)
  const [serviceImportResult, setServiceImportResult] = useState<any>(null)
  const serviceImportRef = useRef<HTMLInputElement>(null)

  // Bundle management
  const [editingBundle, setEditingBundle] = useState<any>(null)
  const [isCreatingBundle, setIsCreatingBundle] = useState(false)

  // Booster Payment Code System
  const [initiatingPayment, setInitiatingPayment] = useState<any>(null)
  const [generatedPaymentCode, setGeneratedPaymentCode] = useState<string | null>(null)
  const [paymentCodeCopied, setPaymentCodeCopied] = useState(false)

  const { data: statsData } = useQuery({
    queryKey: ['admin-stats'],
    queryFn: () => adminApi.getStats(),
    enabled: isAuthenticated && user?.role === 'admin',
  })

  const { data: ordersData, isLoading: ordersLoading } = useQuery({
    queryKey: ['admin-orders', statusFilter],
    queryFn: () => ordersApi.list({ status: statusFilter || undefined, page_size: 100 }),
    enabled: isAuthenticated && user?.role === 'admin',
  })

  const { data: usersData } = useQuery({
    queryKey: ['admin-users'],
    queryFn: () => adminApi.listUsers(),
    enabled: isAuthenticated && user?.role === 'admin' && activeTab === 'users',
  })

  const { data: boostersData } = useQuery({
    queryKey: ['admin-boosters'],
    queryFn: () => adminApi.listBoosters(),
    enabled: isAuthenticated && user?.role === 'admin',
  })

  const { data: servicesData, isLoading: servicesLoading, refetch: refetchServices } = useQuery({
    queryKey: ['admin-services'],
    queryFn: () => servicesApi.listAll(),
    enabled: isAuthenticated && user?.role === 'admin',
    staleTime: 0,
    gcTime: 0,
    refetchOnMount: 'always',
    refetchOnWindowFocus: true,
  })

  const { data: bundlesData, isLoading: bundlesLoading, refetch: refetchBundles } = useQuery({
    queryKey: ['admin-bundles'],
    queryFn: () => marketingApi.getAllBundles(),
    enabled: isAuthenticated && user?.role === 'admin',
    staleTime: 0,
    gcTime: 0,
    refetchOnMount: 'always',
    refetchOnWindowFocus: true,
  })

  const { data: transactionsData, isLoading: transactionsLoading } = useQuery({
    queryKey: ['admin-transactions'],
    queryFn: () => adminApi.listTransactions({ page_size: 100 }),
    enabled: isAuthenticated && user?.role === 'admin' && activeTab === 'transactions',
  })

  const { data: transactionStatsData } = useQuery({
    queryKey: ['admin-transaction-stats'],
    queryFn: () => adminApi.getTransactionStats(),
    enabled: isAuthenticated && user?.role === 'admin' && activeTab === 'transactions',
  })

  const { data: boosterEarningsData, isLoading: earningsLoading } = useQuery({
    queryKey: ['admin-booster-earnings'],
    queryFn: () => adminApi.getBoosterEarnings(),
    enabled: isAuthenticated && user?.role === 'admin' && activeTab === 'booster-pays',
  })

  const { data: boosterPaymentsData, isLoading: paymentsLoading } = useQuery({
    queryKey: ['admin-booster-payments'],
    queryFn: () => boosterPaymentsApi.list({ page_size: 50 }),
    enabled: isAuthenticated && user?.role === 'admin' && activeTab === 'booster-pays',
  })

  const initiatePaymentMutation = useMutation({
    mutationFn: (data: { booster_id: string; amount: number; notes?: string; order_ids?: string[] }) =>
      boosterPaymentsApi.initiate(data),
    onSuccess: (response) => {
      setGeneratedPaymentCode(response.data.payment_code)
      queryClient.invalidateQueries({ queryKey: ['admin-booster-payments'] })
    },
  })

  const markPaymentSentMutation = useMutation({
    mutationFn: (paymentId: string) => boosterPaymentsApi.markSent(paymentId),
    onSuccess: () => {
      setInitiatingPayment(null)
      setGeneratedPaymentCode(null)
      queryClient.invalidateQueries({ queryKey: ['admin-booster-payments'] })
      queryClient.invalidateQueries({ queryKey: ['admin-booster-earnings'] })
    },
  })

  const cancelPaymentMutation = useMutation({
    mutationFn: (paymentId: string) => boosterPaymentsApi.cancel(paymentId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-booster-payments'] })
    },
  })

  // Advertiser payment queries and mutations
  const [initiatingAdvertiserPayment, setInitiatingAdvertiserPayment] = useState<any>(null)
  const [generatedAdvertiserPaymentCode, setGeneratedAdvertiserPaymentCode] = useState<string | null>(null)

  const { data: advertiserEarningsData, isLoading: advertiserEarningsLoading } = useQuery({
    queryKey: ['admin-advertiser-earnings'],
    queryFn: () => adminApi.getAdvertiserEarnings(),
    enabled: isAuthenticated && user?.role === 'admin' && activeTab === 'advertiser-pays',
  })

  const { data: advertiserPaymentsData, isLoading: advertiserPaymentsLoading } = useQuery({
    queryKey: ['admin-advertiser-payments'],
    queryFn: () => advertiserPaymentsApi.list({ page_size: 50 }),
    enabled: isAuthenticated && user?.role === 'admin' && activeTab === 'advertiser-pays',
  })

  const initiateAdvertiserPaymentMutation = useMutation({
    mutationFn: (data: { advertiser_id: string; amount: number; notes?: string; order_ids?: string[] }) =>
      advertiserPaymentsApi.initiate(data),
    onSuccess: (response) => {
      setGeneratedAdvertiserPaymentCode(response.data.payment_code)
      queryClient.invalidateQueries({ queryKey: ['admin-advertiser-payments'] })
    },
    onError: (error: any) => {
      console.error('Failed to initiate advertiser payment:', error)
      alert(`Failed to initiate payment: ${error.response?.data?.detail || error.message}`)
    },
  })

  const markAdvertiserPaymentSentMutation = useMutation({
    mutationFn: (paymentId: string) => advertiserPaymentsApi.markSent(paymentId),
    onSuccess: () => {
      setInitiatingAdvertiserPayment(null)
      setGeneratedAdvertiserPaymentCode(null)
      queryClient.invalidateQueries({ queryKey: ['admin-advertiser-payments'] })
      queryClient.invalidateQueries({ queryKey: ['admin-advertiser-earnings'] })
    },
    onError: (error: any) => {
      console.error('Failed to mark advertiser payment as sent:', error)
      alert(`Failed to mark as sent: ${error.response?.data?.detail || error.message}`)
    },
  })

  const cancelAdvertiserPaymentMutation = useMutation({
    mutationFn: (paymentId: string) => advertiserPaymentsApi.cancel(paymentId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-advertiser-payments'] })
    },
  })

  const { data: applicationsData, isLoading: applicationsLoading } = useQuery({
    queryKey: ['admin-applications', applicationStatusFilter],
    queryFn: () => boosterApplicationsApi.list(applicationStatusFilter || undefined),
    enabled: isAuthenticated && user?.role === 'admin' && activeTab === 'applications',
  })

  const { data: applicationStatsData } = useQuery({
    queryKey: ['admin-application-stats'],
    queryFn: () => boosterApplicationsApi.getStats(),
    enabled: isAuthenticated && user?.role === 'admin' && activeTab === 'applications',
  })

  // Advertiser applications
  const { data: advertiserApplicationsData, isLoading: advertiserApplicationsLoading } = useQuery({
    queryKey: ['admin-advertiser-applications', advertiserApplicationStatusFilter],
    queryFn: () => advertiserApplicationsApi.list(advertiserApplicationStatusFilter || undefined),
    enabled: isAuthenticated && user?.role === 'admin' && activeTab === 'applications',
  })

  const { data: advertiserApplicationStatsData } = useQuery({
    queryKey: ['admin-advertiser-application-stats'],
    queryFn: () => advertiserApplicationsApi.getStats(),
    enabled: isAuthenticated && user?.role === 'admin' && activeTab === 'applications',
  })

  const { data: reviewsData, isLoading: reviewsLoading } = useQuery({
    queryKey: ['admin-reviews'],
    queryFn: () => adminApi.getReviews(),
    enabled: isAuthenticated && user?.role === 'admin' && activeTab === 'reviews',
  })

  // Analytics queries
  const { data: revenueData, isLoading: revenueLoading } = useQuery({
    queryKey: ['analytics-revenue', analyticsDays],
    queryFn: () => analyticsApi.getRevenue(analyticsDays),
    enabled: isAuthenticated && user?.role === 'admin' && activeTab === 'analytics',
  })

  const { data: servicePopularityData, isLoading: popularityLoading } = useQuery({
    queryKey: ['analytics-services', analyticsDays],
    queryFn: () => analyticsApi.getServicePopularity(analyticsDays),
    enabled: isAuthenticated && user?.role === 'admin' && activeTab === 'analytics',
  })

  const { data: peakHoursData, isLoading: peakHoursLoading } = useQuery({
    queryKey: ['analytics-peak-hours', analyticsDays],
    queryFn: () => analyticsApi.getPeakHours(analyticsDays),
    enabled: isAuthenticated && user?.role === 'admin' && activeTab === 'analytics',
  })

  const { data: retentionData, isLoading: retentionLoading } = useQuery({
    queryKey: ['analytics-retention', analyticsDays],
    queryFn: () => analyticsApi.getCustomerRetention(analyticsDays > 90 ? analyticsDays : 90),
    enabled: isAuthenticated && user?.role === 'admin' && activeTab === 'analytics',
  })

  // Operations queries
  const { data: slaStatsData, isLoading: slaStatsLoading } = useQuery({
    queryKey: ['sla-stats', slaDays],
    queryFn: () => operationsApi.getSLAStats(slaDays),
    enabled: isAuthenticated && user?.role === 'admin' && activeTab === 'operations',
  })

  const { data: slaConfigsData } = useQuery({
    queryKey: ['sla-configs'],
    queryFn: () => operationsApi.getSLAConfigs(),
    enabled: isAuthenticated && user?.role === 'admin' && activeTab === 'operations',
  })

  const { data: slaBreachesData } = useQuery({
    queryKey: ['sla-breaches'],
    queryFn: () => operationsApi.getSLABreaches({ limit: 50 }),
    enabled: isAuthenticated && user?.role === 'admin' && activeTab === 'operations',
  })

  const { data: disputesData, isLoading: disputesLoading } = useQuery({
    queryKey: ['disputes', disputeStatusFilter],
    queryFn: () => operationsApi.getDisputes({ status: disputeStatusFilter || undefined, limit: 50 }),
    enabled: isAuthenticated && user?.role === 'admin' && activeTab === 'operations',
  })

  const { data: disputeStatsData } = useQuery({
    queryKey: ['dispute-stats'],
    queryFn: () => operationsApi.getDisputeStats(),
    enabled: isAuthenticated && user?.role === 'admin' && activeTab === 'operations',
  })

  const { data: shiftsData, isLoading: shiftsLoading } = useQuery({
    queryKey: ['shifts'],
    queryFn: () => operationsApi.getShifts(),
    enabled: isAuthenticated && user?.role === 'admin' && activeTab === 'operations',
  })

  const { data: autoAssignData } = useQuery({
    queryKey: ['auto-assign-config'],
    queryFn: () => operationsApi.getAutoAssignConfig(),
    enabled: isAuthenticated && user?.role === 'admin' && activeTab === 'operations',
  })

  // Booster recommendations query (when assigning an order)
  const { data: recommendationsData, isLoading: recommendationsLoading } = useQuery({
    queryKey: ['booster-recommendations', assigningOrder?.id],
    queryFn: () => operationsApi.getBoosterRecommendations(assigningOrder!.id),
    enabled: !!assigningOrder,
  })

  const createSLAConfigMutation = useMutation({
    mutationFn: (data: { service_id?: string; category?: string; max_assignment_time: number; max_start_time: number; max_completion_time?: number }) =>
      operationsApi.createSLAConfig(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['sla-configs'] })
      setIsCreatingSLA(false)
    },
  })

  const updateSLAConfigMutation = useMutation({
    mutationFn: ({ configId, data }: { configId: string; data: { max_assignment_time?: number; max_start_time?: number; max_completion_time?: number; warning_threshold?: number; critical_threshold?: number } }) =>
      operationsApi.updateSLAConfig(configId, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['sla-configs'] })
      setEditingSLAConfig(null)
    },
  })

  const deleteSLAConfigMutation = useMutation({
    mutationFn: (configId: string) => operationsApi.deleteSLAConfig(configId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['sla-configs'] })
    },
  })

  const updateDisputeStatusMutation = useMutation({
    mutationFn: ({ disputeId, data }: { disputeId: string; data: { status: string; assigned_to?: string } }) =>
      operationsApi.updateDisputeStatus(disputeId, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['disputes'] })
      queryClient.invalidateQueries({ queryKey: ['dispute-stats'] })
    },
  })

  const resolveDisputeMutation = useMutation({
    mutationFn: ({ disputeId, data }: { disputeId: string; data: { resolution_type: string; resolution_notes: string; refund_amount?: number } }) =>
      operationsApi.resolveDispute(disputeId, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['disputes'] })
      queryClient.invalidateQueries({ queryKey: ['dispute-stats'] })
      setSelectedDispute(null)
    },
  })

  const assignBoosterMutation = useMutation({
    mutationFn: ({ orderId, boosterId }: { orderId: string; boosterId: string }) =>
      adminApi.assignBooster(orderId, boosterId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-orders'] })
      setAssigningOrder(null)
    },
  })

  const createServiceMutation = useMutation({
    mutationFn: (data: CreateServiceData) => servicesApi.create(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-services'] })
      queryClient.invalidateQueries({ queryKey: ['services'] })
      setIsCreatingService(false)
    },
    onError: (error: unknown) => {
      const axiosError = error as { response?: { data?: { detail?: string } } }
      const detail = axiosError.response?.data?.detail || 'Failed to create service'
      alert(detail)
    },
  })

  const updateServiceMutation = useMutation({
    mutationFn: ({ id, data }: { id: string; data: Partial<CreateServiceData> }) =>
      servicesApi.update(id, data),
    onError: (error: unknown) => {
      const axiosError = error as { response?: { data?: { detail?: string } } }
      const detail = axiosError.response?.data?.detail || 'Failed to update service'
      alert(detail)
    },
    onSuccess: async () => {
      setEditingService(null)
      await refetchServices()
      queryClient.invalidateQueries({ queryKey: ['services'] })
    },
  })

  const deleteServiceMutation = useMutation({
    mutationFn: (id: string) => servicesApi.delete(id),
    onError: (error: unknown) => {
      const axiosError = error as { response?: { data?: { detail?: string } } }
      const detail = axiosError.response?.data?.detail || 'Failed to delete service'
      alert(detail)
    },
    onSuccess: async () => {
      // Force immediate refetch to get fresh data
      await refetchServices()
      // Invalidate customer cache
      queryClient.invalidateQueries({ queryKey: ['services'] })
    },
  })

  const uploadImageMutation = useMutation({
    mutationFn: ({ id, file }: { id: string; file: File }) =>
      servicesApi.uploadImage(id, file),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-services'] })
    },
  })

  const deleteImageMutation = useMutation({
    mutationFn: (id: string) => servicesApi.deleteImage(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-services'] })
    },
  })

  const importServicesMutation = useMutation({
    mutationFn: ({ file, updateExisting }: { file: File; updateExisting: boolean }) =>
      servicesApi.importJson(file, updateExisting),
    onSuccess: (res) => {
      setServiceImportResult(res.data)
      queryClient.invalidateQueries({ queryKey: ['admin-services'] })
    },
    onError: (err: any) => {
      alert('Import failed: ' + (err.response?.data?.detail || err.message))
    },
  })

  // Bundle mutations
  const createBundleMutation = useMutation({
    mutationFn: (data: {
      name: string
      description: string
      discount_type: string
      discount_value: number
      service_items: Array<{ service_id: string; quantity?: number }>
      price_eu: number
      price_us: number
      price_kr?: number
      price_tw?: number
      image_url?: string
      starts_at?: string
      ends_at?: string
      max_purchases?: number
    }) => marketingApi.createBundle(data),
    onSuccess: async () => {
      await refetchBundles()
      queryClient.invalidateQueries({ queryKey: ['bundles'] })
      setIsCreatingBundle(false)
    },
  })

  const updateBundleMutation = useMutation({
    mutationFn: ({ id, data }: { id: string; data: Parameters<typeof marketingApi.updateBundle>[1] }) =>
      marketingApi.updateBundle(id, data),
    onSuccess: async () => {
      await refetchBundles()
      queryClient.invalidateQueries({ queryKey: ['bundles'] })
      setEditingBundle(null)
    },
  })

  const deleteBundleMutation = useMutation({
    mutationFn: (id: string) => marketingApi.deleteBundle(id),
    onSuccess: async () => {
      await refetchBundles()
      queryClient.invalidateQueries({ queryKey: ['bundles'] })
    },
    onError: (error: unknown) => {
      const axiosError = error as { response?: { data?: { detail?: string } } }
      const detail = axiosError.response?.data?.detail || 'Failed to delete bundle'
      alert(detail)
    },
  })

  const handleExportServices = async () => {
    try {
      const response = await servicesApi.exportJson()
      const data = response.data
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `services_export_${new Date().toISOString().split('T')[0]}.json`
      a.click()
      URL.revokeObjectURL(url)
    } catch (err: any) {
      alert('Export failed: ' + (err.response?.data?.detail || err.message))
    }
  }

  const handleServiceImportFile = (e: React.ChangeEvent<HTMLInputElement>, updateExisting: boolean) => {
    const file = e.target.files?.[0]
    if (file) {
      importServicesMutation.mutate({ file, updateExisting })
    }
  }

  const updateOrderMutation = useMutation({
    mutationFn: ({ id, data }: { id: string; data: { status?: string } }) =>
      ordersApi.update(id, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-orders'] })
      queryClient.invalidateQueries({ queryKey: ['admin-stats'] })
    },
  })

  const completeOrderMutation = useMutation({
    mutationFn: (id: string) => ordersApi.complete(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-orders'] })
      queryClient.invalidateQueries({ queryKey: ['admin-stats'] })
    },
  })

  const recordPaymentMutation = useMutation({
    mutationFn: (data: { order_id: string; gold_amount: number; character_received: string; realm_received: string; total_gold?: number }) =>
      adminApi.recordTransaction({
        ...data,
        type: 'payment',
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-orders'] })
      setSelectedOrder(null)
    },
  })

  const recordPayoutMutation = useMutation({
    mutationFn: (data: { order_id: string; gold_amount: number; character_received: string; realm_received: string; notes?: string }) =>
      adminApi.recordTransaction({
        ...data,
        type: 'payout',
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-booster-earnings'] })
      queryClient.invalidateQueries({ queryKey: ['admin-transactions'] })
      queryClient.invalidateQueries({ queryKey: ['admin-transaction-stats'] })
      setPayoutOrder(null)
    },
  })

  const reviewApplicationMutation = useMutation({
    mutationFn: ({ id, data }: { id: string; data: { approved: boolean; admin_notes?: string } }) =>
      boosterApplicationsApi.review(id, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-applications'] })
      queryClient.invalidateQueries({ queryKey: ['admin-application-stats'] })
      setReviewingApplication(null)
    },
  })

  const deleteApplicationMutation = useMutation({
    mutationFn: (id: string) => boosterApplicationsApi.delete(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-applications'] })
      queryClient.invalidateQueries({ queryKey: ['admin-application-stats'] })
    },
  })

  const reviewAdvertiserApplicationMutation = useMutation({
    mutationFn: ({ id, data }: { id: string; data: { approved: boolean; admin_notes?: string } }) =>
      advertiserApplicationsApi.review(id, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-advertiser-applications'] })
      queryClient.invalidateQueries({ queryKey: ['admin-advertiser-application-stats'] })
      setReviewingAdvertiserApplication(null)
    },
  })

  const deleteAdvertiserApplicationMutation = useMutation({
    mutationFn: (id: string) => advertiserApplicationsApi.delete(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-advertiser-applications'] })
      queryClient.invalidateQueries({ queryKey: ['admin-advertiser-application-stats'] })
    },
  })

  const banUserMutation = useMutation({
    mutationFn: ({ id, ban, reason }: { id: string; ban: boolean; reason?: string }) =>
      adminApi.banUser(id, ban, reason),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-users'] })
      setSelectedUserForAction(null)
      setShowBanModal(false)
      setBanReason('')
    },
  })

  const deleteUserMutation = useMutation({
    mutationFn: (id: string) => adminApi.deleteUser(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-users'] })
      setSelectedUserForAction(null)
    },
  })

  const updateUserRoleMutation = useMutation({
    mutationFn: ({ id, role }: { id: string; role: string }) =>
      adminApi.updateUser(id, { role }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-users'] })
      setSelectedUserForAction(null)
    },
  })

  if (!isAuthenticated) {
    return <Navigate to="/" replace />
  }

  if (user?.role !== 'admin') {
    return (
      <div className="py-12">
        <div className="container mx-auto px-4 text-center">
          <h1 className="text-3xl font-bold text-red-400">Access Denied</h1>
          <p className="text-gray-400 mt-4">You don't have permission to view this page.</p>
        </div>
      </div>
    )
  }

  const orders: Order[] = ordersData?.data?.orders || []
  const users: User[] = usersData?.data || []
  const filteredUsers = users.filter((u) => {
    const matchesSearch = !userSearch ||
      u.discord_username.toLowerCase().includes(userSearch.toLowerCase()) ||
      u.discord_id.includes(userSearch)
    const matchesRole = !userRoleFilter || u.role === userRoleFilter
    return matchesSearch && matchesRole
  })
  const boosters: User[] = boostersData?.data || []
  const services: Service[] = servicesData?.data || []
  const bundles = bundlesData?.data?.bundles || []

  const stats = statsData?.data || {
    total_orders: 0,
    orders_by_status: {},
    total_gold_earned: 0,
    orders_today: 0,
  }

  const handleImageUpload = (serviceId: string, file: File) => {
    uploadImageMutation.mutate({ id: serviceId, file })
  }

  // Create a map to look up booster info by ID
  const boosterMap = new Map(boosters.map(b => [b.id, b]))

  const formatDate = (dateString: string) =>
    new Date(dateString).toLocaleDateString('en-US', {
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    })

  return (
    <div className="py-6 sm:py-12">
      <div className="container mx-auto px-4">
        <h1 className="text-2xl sm:text-3xl font-bold mb-6 sm:mb-8">Admin Dashboard</h1>

        {/* Stats Overview */}
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3 sm:gap-4 mb-6 sm:mb-8">
          <div className="card p-4 sm:p-6">
            <div className="text-xl sm:text-3xl font-bold text-wow-gold">{stats.total_orders}</div>
            <div className="text-gray-400 text-xs sm:text-sm">Total Orders</div>
          </div>
          <div className="card p-4 sm:p-6">
            <div className="text-xl sm:text-3xl font-bold text-blue-400">{stats.orders_today}</div>
            <div className="text-gray-400 text-xs sm:text-sm">Today</div>
          </div>
          <div className="card p-4 sm:p-6">
            <div className="text-xl sm:text-3xl font-bold text-yellow-400">
              {stats.orders_by_status?.pending || 0}
            </div>
            <div className="text-gray-400 text-xs sm:text-sm">Pending</div>
          </div>
          <div className="card p-4 sm:p-6">
            <div className="text-lg sm:text-3xl font-bold text-green-400">
              {formatGold(stats.total_gold_earned)}g
            </div>
            <div className="text-gray-400 text-xs sm:text-sm">Server Revenue</div>
          </div>
        </div>

        {/* Tabs - scrollable on mobile */}
        <div className="overflow-x-auto mb-6 -mx-4 px-4 sm:mx-0 sm:px-0">
          <div className="flex space-x-2 sm:space-x-4 min-w-max">
            {(['orders', 'services', 'transactions', 'booster-pays', 'advertiser-pays', 'applications', 'reviews', 'analytics', 'operations', 'audit', 'webhooks', 'import', 'users', 'stats'] as const).map((tab) => (
              <button
                key={tab}
                onClick={() => setActiveTab(tab)}
                className={`px-3 sm:px-4 py-2 rounded whitespace-nowrap text-sm sm:text-base ${
                  activeTab === tab ? 'bg-wow-gold text-black' : 'bg-wow-card hover:bg-wow-accent'
                }`}
              >
                {tab === 'booster-pays' ? 'Booster Pays' : tab === 'advertiser-pays' ? 'Advertiser Pays' : tab === 'audit' ? 'Audit Log' : tab.charAt(0).toUpperCase() + tab.slice(1)}
              </button>
            ))}
          </div>
        </div>

        {/* Orders Tab */}
        {activeTab === 'orders' && (
          <div className="card p-4 sm:p-6">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
              <h2 className="text-lg sm:text-xl font-bold">Orders</h2>
              <select
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                className="select w-full sm:w-40"
              >
                <option value="">All Status</option>
                <option value="pending">Pending</option>
                <option value="confirmed">Confirmed</option>
                <option value="in_progress">In Progress</option>
                <option value="completed">Completed</option>
                <option value="cancelled">Cancelled</option>
              </select>
            </div>

            {ordersLoading ? (
              <div className="text-center py-8 text-gray-400">Loading...</div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full">
                  <thead>
                    <tr className="text-left text-gray-400 border-b border-gray-700">
                      <th className="pb-3 pr-4">Order</th>
                      <th className="pb-3 pr-4">Customer</th>
                      <th className="pb-3 pr-4">Character</th>
                      <th className="pb-3 pr-4">Status</th>
                      <th className="pb-3 pr-4">Booster</th>
                      <th className="pb-3 pr-4">Total/Paid</th>
                      <th className="pb-3">Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {orders.map((order) => (
                      <tr key={order.id} className="border-b border-gray-800">
                        <td className="py-4 pr-4 font-mono">{order.order_number}</td>
                        <td className="py-4 pr-4">
                          <div className="flex items-center space-x-2">
                            {order.customer_discord_avatar && (
                              <img
                                src={order.customer_discord_avatar}
                                alt=""
                                className="w-6 h-6 rounded-full"
                              />
                            )}
                            <span>{order.customer_discord_username || 'Unknown'}</span>
                          </div>
                        </td>
                        <td className="py-4 pr-4">
                          {order.character_name}-{order.character_realm}
                        </td>
                        <td className="py-4 pr-4">
                          <span className={`px-2 py-1 rounded text-sm ${statusConfig[order.status]?.bg || 'bg-gray-400/20'} ${statusConfig[order.status]?.color || 'text-gray-400'}`}>
                            {statusConfig[order.status]?.label || order.status}
                          </span>
                        </td>
                        <td className="py-4 pr-4">
                          {order.booster_id ? (
                            <div className="flex items-center space-x-2">
                              {boosterMap.get(order.booster_id)?.discord_avatar && (
                                <img
                                  src={boosterMap.get(order.booster_id)?.discord_avatar || ''}
                                  alt=""
                                  className="w-6 h-6 rounded-full"
                                />
                              )}
                              <span className="text-blue-400">
                                {boosterMap.get(order.booster_id)?.discord_username || 'Unknown'}
                              </span>
                            </div>
                          ) : (
                            <span className="text-gray-500">Unassigned</span>
                          )}
                        </td>
                        <td className="py-4 pr-4">
                          <div className={isCustomOrder(order) ? 'text-purple-400' : 'text-wow-gold'}>
                            {formatOrderPrice(order)}
                          </div>
                          <div className="text-xs text-gray-400">
                            Paid: {formatGold(order.gold_paid)}g
                          </div>
                        </td>
                        <td className="py-4">
                          <div className="flex space-x-2">
                            {order.status === 'pending' && isCustomOrder(order) && (
                              <button
                                onClick={() => setSelectedOrder(order)}
                                className="text-xs bg-purple-600 hover:bg-purple-700 px-2 py-1 rounded"
                              >
                                Set Price
                              </button>
                            )}
                            {order.status === 'pending' && !isCustomOrder(order) && (
                              <button
                                onClick={() => setSelectedOrder(order)}
                                className="text-xs bg-green-600 hover:bg-green-700 px-2 py-1 rounded"
                              >
                                Confirm Pay
                              </button>
                            )}
                            {!order.booster_id && order.status !== 'cancelled' && order.status !== 'completed' && (
                              <button
                                onClick={() => setAssigningOrder(order)}
                                className="text-xs bg-blue-600 hover:bg-blue-700 px-2 py-1 rounded"
                              >
                                Assign
                              </button>
                            )}
                            {order.status === 'in_progress' && (
                              <button
                                onClick={() => completeOrderMutation.mutate(order.id)}
                                className="text-xs bg-wow-gold text-black px-2 py-1 rounded"
                              >
                                Complete
                              </button>
                            )}
                            {order.status !== 'cancelled' && order.status !== 'completed' && (
                              <button
                                onClick={() =>
                                  updateOrderMutation.mutate({
                                    id: order.id,
                                    data: { status: 'cancelled' },
                                  })
                                }
                                className="text-xs bg-red-600 hover:bg-red-700 px-2 py-1 rounded"
                              >
                                Cancel
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}

        {/* Services Tab */}
        {activeTab === 'services' && (
          <div className="card p-4 sm:p-6">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
              <h2 className="text-lg sm:text-xl font-bold">Services</h2>
              <div className="flex flex-wrap gap-2">
                <button
                  onClick={() => setShowServiceImport(true)}
                  className="btn-secondary text-sm"
                >
                  Import JSON
                </button>
                <button
                  onClick={handleExportServices}
                  className="btn-secondary text-sm"
                >
                  Export JSON
                </button>
                <button
                  onClick={() => setIsCreatingService(true)}
                  className="btn-primary"
                >
                  + Add Service
                </button>
              </div>
            </div>

            {servicesLoading ? (
              <div className="text-center py-8 text-gray-400">Loading...</div>
            ) : (
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                {services.map((service) => (
                  <div
                    key={service.id}
                    className="bg-wow-accent rounded-lg p-4 relative"
                  >
                    {/* Service Image */}
                    <div className="relative mb-3">
                      {service.image_url ? (
                        <div className="relative">
                          <img
                            src={`${API_URL}${service.image_url}`}
                            alt={service.name}
                            className="w-full h-32 object-cover rounded"
                          />
                          <button
                            onClick={() => deleteImageMutation.mutate(service.id)}
                            className="absolute top-1 right-1 bg-red-600 hover:bg-red-700 text-white p-1 rounded text-xs"
                          >
                            X
                          </button>
                        </div>
                      ) : (
                        <label className="flex items-center justify-center w-full h-32 border-2 border-dashed border-gray-600 rounded cursor-pointer hover:border-wow-gold transition-colors">
                          <div className="text-center text-gray-400">
                            <div className="text-2xl mb-1">+</div>
                            <div className="text-xs">Upload Image</div>
                          </div>
                          <input
                            type="file"
                            accept="image/*"
                            className="hidden"
                            onChange={(e) => {
                              const file = e.target.files?.[0]
                              if (file) handleImageUpload(service.id, file)
                            }}
                          />
                        </label>
                      )}
                    </div>

                    {/* Service Info */}
                    <div className="flex items-start justify-between">
                      <div className="flex-1">
                        <h3 className="font-bold">{service.name}</h3>
                        <p className="text-sm text-gray-400">
                          {categoryOptions.find(c => c.value === service.category)?.label}
                        </p>
                        <p className="text-wow-gold text-sm mt-1">
                          EU: {service.price_eu.toLocaleString()}g
                        </p>
                      </div>
                      <div className="flex flex-col gap-1">
                        <span className={`text-xs px-2 py-1 rounded ${service.is_active ? 'bg-green-500/20 text-green-400' : 'bg-red-500/20 text-red-400'}`}>
                          {service.is_active ? 'Active' : 'Inactive'}
                        </span>
                      </div>
                    </div>

                    {/* Actions */}
                    <div className="flex gap-2 mt-3">
                      <button
                        type="button"
                        onClick={() => setEditingService(service)}
                        className="flex-1 text-xs bg-blue-600 hover:bg-blue-700 px-2 py-1 rounded"
                      >
                        Edit
                      </button>
                      <button
                        type="button"
                        onClick={() => updateServiceMutation.mutate({
                          id: service.id,
                          data: { is_active: !service.is_active }
                        })}
                        className="flex-1 text-xs bg-yellow-600 hover:bg-yellow-700 px-2 py-1 rounded"
                      >
                        {service.is_active ? 'Disable' : 'Enable'}
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          if (confirm('Delete this service?')) {
                            deleteServiceMutation.mutate(service.id)
                          }
                        }}
                        className="text-xs bg-red-600 hover:bg-red-700 px-2 py-1 rounded"
                      >
                        Delete
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}

            {/* Bundles Section */}
            <div className="mt-8">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
                <h2 className="text-lg sm:text-xl font-bold">Bundles</h2>
                <button
                  onClick={() => setIsCreatingBundle(true)}
                  className="btn-primary"
                >
                  + Add Bundle
                </button>
              </div>

              {bundlesLoading ? (
                <div className="text-center py-8 text-gray-400">Loading...</div>
              ) : bundles.length === 0 ? (
                <div className="text-center py-8 text-gray-400">No bundles created yet</div>
              ) : (
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                  {bundles.map((bundle: any) => (
                    <div
                      key={bundle.id}
                      className="bg-wow-accent rounded-lg p-4 relative"
                    >
                      {/* Bundle Image */}
                      {bundle.image_url && (
                        <div className="mb-3">
                          <img
                            src={bundle.image_url}
                            alt={bundle.name}
                            className="w-full h-32 object-cover rounded"
                          />
                        </div>
                      )}

                      {/* Bundle Info */}
                      <div className="flex items-start justify-between">
                        <div className="flex-1">
                          <h3 className="font-bold">{bundle.name}</h3>
                          <p className="text-sm text-gray-400 line-clamp-2">{bundle.description}</p>
                          <p className="text-wow-gold text-sm mt-1">
                            EU: {bundle.price_eu?.toLocaleString()}g
                          </p>
                          <p className="text-xs text-gray-500 mt-1">
                            {bundle.discount_type === 'percentage' ? `${bundle.discount_value}% off` : `${bundle.discount_value}g off`}
                          </p>
                          <p className="text-xs text-gray-500">
                            {bundle.items?.length || 0} services included
                          </p>
                        </div>
                        <div className="flex flex-col gap-1">
                          <span className={`text-xs px-2 py-1 rounded ${bundle.is_active ? 'bg-green-500/20 text-green-400' : 'bg-red-500/20 text-red-400'}`}>
                            {bundle.is_active ? 'Active' : 'Inactive'}
                          </span>
                          {bundle.times_purchased > 0 && (
                            <span className="text-xs text-gray-400">
                              {bundle.times_purchased} sold
                            </span>
                          )}
                        </div>
                      </div>

                      {/* Actions */}
                      <div className="flex gap-2 mt-3">
                        <button
                          onClick={() => setEditingBundle(bundle)}
                          className="flex-1 text-xs bg-blue-600 hover:bg-blue-700 px-2 py-1 rounded"
                        >
                          Edit
                        </button>
                        <button
                          onClick={() => updateBundleMutation.mutate({
                            id: bundle.id,
                            data: { is_active: !bundle.is_active }
                          })}
                          className="flex-1 text-xs bg-yellow-600 hover:bg-yellow-700 px-2 py-1 rounded"
                        >
                          {bundle.is_active ? 'Disable' : 'Enable'}
                        </button>
                        <button
                          onClick={() => {
                            if (confirm('Delete this bundle?')) {
                              deleteBundleMutation.mutate(bundle.id)
                            }
                          }}
                          className="text-xs bg-red-600 hover:bg-red-700 px-2 py-1 rounded"
                        >
                          Delete
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}

        {/* Transactions Tab */}
        {activeTab === 'transactions' && (
          <div className="space-y-4 sm:space-y-6">
            {/* Transaction Stats */}
            {transactionStatsData?.data && (
              <div className="grid grid-cols-2 md:grid-cols-4 gap-3 sm:gap-4">
                <div className="card p-4 sm:p-6">
                  <div className="text-lg sm:text-2xl font-bold text-green-400">
                    {(transactionStatsData.data.total_payments_received || 0).toLocaleString()}g
                  </div>
                  <div className="text-gray-400 text-xs sm:text-sm">Payments Received</div>
                </div>
                <div className="card p-4 sm:p-6">
                  <div className="text-lg sm:text-2xl font-bold text-red-400">
                    {(transactionStatsData.data.total_refunds || 0).toLocaleString()}g
                  </div>
                  <div className="text-gray-400 text-xs sm:text-sm">Refunds</div>
                </div>
                <div className="card p-4 sm:p-6">
                  <div className="text-lg sm:text-2xl font-bold text-blue-400">
                    {(transactionStatsData.data.total_payouts || 0).toLocaleString()}g
                  </div>
                  <div className="text-gray-400 text-xs sm:text-sm">Booster Payouts</div>
                </div>
                <div className="card p-4 sm:p-6">
                  <div className="text-lg sm:text-2xl font-bold text-wow-gold">
                    {(transactionStatsData.data.net_gold || 0).toLocaleString()}g
                  </div>
                  <div className="text-gray-400 text-xs sm:text-sm">Net Gold</div>
                </div>
              </div>
            )}

            {/* Top Receiving Characters */}
            {transactionStatsData?.data?.top_receiving_characters?.length > 0 && (
              <div className="card p-4 sm:p-6">
                <h3 className="text-base sm:text-lg font-bold mb-3">Top Receiving Characters</h3>
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
                  {transactionStatsData?.data?.top_receiving_characters?.map((char: { character: string; realm: string; total_gold: number; transaction_count: number }, i: number) => (
                    <div key={i} className="bg-wow-accent rounded p-3">
                      <div className="font-bold">{char.character}-{char.realm}</div>
                      <div className="text-wow-gold">{char.total_gold.toLocaleString()}g</div>
                      <div className="text-xs text-gray-400">{char.transaction_count} transactions</div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Transactions List */}
            <div className="card p-4 sm:p-6">
              <h2 className="text-lg sm:text-xl font-bold mb-4">Transaction History</h2>
              {transactionsLoading ? (
                <div className="text-center py-8 text-gray-400">Loading...</div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full">
                    <thead>
                      <tr className="text-left text-gray-400 border-b border-gray-700">
                        <th className="pb-3 pr-4">Date</th>
                        <th className="pb-3 pr-4">Order</th>
                        <th className="pb-3 pr-4">Type</th>
                        <th className="pb-3 pr-4">Amount</th>
                        <th className="pb-3 pr-4">Received By</th>
                        <th className="pb-3 pr-4">Method</th>
                        <th className="pb-3">Confirmed By</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(transactionsData?.data?.transactions || []).map((t: Transaction) => (
                        <tr key={t.id} className="border-b border-gray-800">
                          <td className="py-3 pr-4 text-sm text-gray-400">
                            {formatDate(t.created_at)}
                          </td>
                          <td className="py-3 pr-4 font-mono text-sm">
                            {t.order_number || '-'}
                          </td>
                          <td className="py-3 pr-4">
                            <span className={`px-2 py-1 rounded text-xs ${
                              t.type === 'payment' ? 'bg-green-500/20 text-green-400' :
                              t.type === 'refund' ? 'bg-red-500/20 text-red-400' :
                              'bg-blue-500/20 text-blue-400'
                            }`}>
                              {t.type}
                            </span>
                          </td>
                          <td className="py-3 pr-4 text-wow-gold font-bold">
                            {t.gold_amount.toLocaleString()}g
                          </td>
                          <td className="py-3 pr-4 text-sm">
                            {t.character_received}-{t.realm_received}
                          </td>
                          <td className="py-3 pr-4 text-sm text-gray-400">
                            {t.payment_method || '-'}
                          </td>
                          <td className="py-3 text-sm text-gray-400">
                            {t.confirmed_by_discord_username || '-'}
                          </td>
                        </tr>
                      ))}
                      {(!transactionsData?.data?.transactions || transactionsData.data.transactions.length === 0) && (
                        <tr>
                          <td colSpan={7} className="py-8 text-center text-gray-400">
                            No transactions recorded yet
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>
        )}

        {/* Booster Pays Tab */}
        {activeTab === 'booster-pays' && (
          <div className="space-y-4 sm:space-y-6">
            {/* Booster Totals Summary - Priority */}
            <div className="card p-4 sm:p-6">
              <h2 className="text-lg sm:text-xl font-bold mb-4">Booster Earnings Summary</h2>
              {earningsLoading ? (
                <div className="text-center py-8 text-gray-400">Loading...</div>
              ) : (
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                  {boosterEarningsData?.data?.booster_totals?.map((booster: any) => (
                    <div key={booster.booster_id} className="bg-wow-accent rounded-lg p-4">
                      <div className="flex items-center justify-between mb-3">
                        <div className="flex items-center space-x-3">
                          {booster.booster_avatar && (
                            <img
                              src={booster.booster_avatar}
                              alt={booster.booster_name}
                              className="w-10 h-10 rounded-full"
                            />
                          )}
                          <div>
                            <div className="font-bold">{booster.booster_name}</div>
                            <div className="text-sm text-gray-400">{booster.order_count} orders</div>
                          </div>
                        </div>
                        {booster.total_unpaid > 0 && (
                          <button
                            onClick={() => setInitiatingPayment(booster)}
                            className="text-xs bg-green-600 hover:bg-green-700 px-3 py-1.5 rounded font-medium"
                          >
                            Pay Now
                          </button>
                        )}
                      </div>
                      <div className="space-y-1 text-sm">
                        <div className="flex justify-between">
                          <span className="text-gray-400">Total Earnings:</span>
                          <span className="text-wow-gold">{booster.total_earnings?.toLocaleString()}g</span>
                        </div>
                        <div className="flex justify-between">
                          <span className="text-gray-400">Paid Out:</span>
                          <span className="text-green-400">{booster.total_paid?.toLocaleString()}g</span>
                        </div>
                        <div className="flex justify-between font-bold">
                          <span className="text-gray-400">Unpaid:</span>
                          <span className={booster.total_unpaid > 0 ? 'text-red-400' : 'text-green-400'}>
                            {booster.total_unpaid?.toLocaleString()}g
                          </span>
                        </div>
                      </div>
                    </div>
                  ))}
                  {boosterEarningsData?.data?.booster_totals?.length === 0 && (
                    <div className="col-span-full text-center py-4 text-gray-400">
                      No booster earnings yet
                    </div>
                  )}
                </div>
              )}
            </div>

            {/* Order Details */}
            <div className="card p-4 sm:p-6">
              <h2 className="text-lg sm:text-xl font-bold mb-4">Order Earnings Detail</h2>
              <div className="overflow-x-auto">
                <table className="w-full">
                  <thead>
                    <tr className="text-left text-gray-400 border-b border-gray-700">
                      <th className="pb-3 pr-4">Order</th>
                      <th className="pb-3 pr-4">Service</th>
                      <th className="pb-3 pr-4">Booster</th>
                      <th className="pb-3 pr-4">Status</th>
                      <th className="pb-3 pr-4 text-right">Gold Paid</th>
                      <th className="pb-3 pr-4 text-right">Booster Cut (65%)</th>
                      <th className="pb-3 pr-4 text-right">Paid Out</th>
                      <th className="pb-3 pr-4 text-right">Unpaid</th>
                    </tr>
                  </thead>
                  <tbody>
                    {boosterEarningsData?.data?.orders?.map((earning: any) => (
                      <tr key={earning.order_id} className="border-b border-gray-800">
                        <td className="py-3 pr-4 font-mono text-sm">{earning.order_number}</td>
                        <td className="py-3 pr-4">{earning.service_name}</td>
                        <td className="py-3 pr-4">
                          <div className="flex items-center space-x-2">
                            {earning.booster_avatar && (
                              <img
                                src={earning.booster_avatar}
                                alt={earning.booster_name}
                                className="w-6 h-6 rounded-full"
                              />
                            )}
                            <span>{earning.booster_name}</span>
                          </div>
                        </td>
                        <td className="py-3 pr-4">
                          <span className={`px-2 py-1 rounded text-xs ${
                            earning.status === 'completed' ? 'bg-wow-gold/20 text-wow-gold' :
                            earning.status === 'in_progress' ? 'bg-blue-400/20 text-blue-400' :
                            'bg-gray-600/20 text-gray-400'
                          }`}>
                            {earning.status.replace('_', ' ')}
                          </span>
                        </td>
                        <td className="py-3 pr-4 text-right">{earning.gold_paid?.toLocaleString()}g</td>
                        <td className="py-3 pr-4 text-right text-wow-gold">{earning.booster_earnings?.toLocaleString()}g</td>
                        <td className="py-3 pr-4 text-right text-green-400">{earning.paid_out?.toLocaleString()}g</td>
                        <td className={`py-3 pr-4 text-right font-bold ${earning.unpaid > 0 ? 'text-red-400' : 'text-green-400'}`}>
                          {earning.unpaid?.toLocaleString()}g
                        </td>
                      </tr>
                    ))}
                    {boosterEarningsData?.data?.orders?.length === 0 && (
                      <tr>
                        <td colSpan={8} className="py-8 text-center text-gray-400">
                          No booster earnings yet
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </div>

            {/* Payment History */}
            <div className="card p-4 sm:p-6">
              <h2 className="text-lg sm:text-xl font-bold mb-4">Payment History (Last 20)</h2>
              {paymentsLoading ? (
                <div className="text-center py-4 text-gray-400">Loading...</div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full">
                    <thead>
                      <tr className="text-left text-gray-400 border-b border-gray-700">
                        <th className="pb-3 pr-4">Booster</th>
                        <th className="pb-3 pr-4">Amount</th>
                        <th className="pb-3 pr-4">Status</th>
                        <th className="pb-3 pr-4">Initiated</th>
                        <th className="pb-3 pr-4">Confirmed</th>
                        <th className="pb-3">Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {boosterPaymentsData?.data?.payments?.slice(0, 20).map((payment: any) => (
                        <tr key={payment.id} className="border-b border-gray-800">
                          <td className="py-3 pr-4">{payment.booster_name}</td>
                          <td className="py-3 pr-4 text-wow-gold font-bold">{payment.amount?.toLocaleString()}g</td>
                          <td className="py-3 pr-4">
                            <span className={`px-2 py-1 rounded text-xs ${
                              payment.status === 'confirmed' ? 'bg-green-500/20 text-green-400' :
                              payment.status === 'awaiting_confirmation' ? 'bg-yellow-500/20 text-yellow-400' :
                              payment.status === 'pending' ? 'bg-blue-500/20 text-blue-400' :
                              payment.status === 'expired' ? 'bg-red-500/20 text-red-400' :
                              'bg-gray-500/20 text-gray-400'
                            }`}>
                              {payment.status === 'awaiting_confirmation' ? 'Awaiting Booster' : payment.status}
                            </span>
                          </td>
                          <td className="py-3 pr-4 text-sm text-gray-400">
                            {new Date(payment.created_at).toLocaleDateString()}
                          </td>
                          <td className="py-3 pr-4 text-sm">
                            {payment.confirmed_at ? (
                              <span className="text-green-400">{new Date(payment.confirmed_at).toLocaleDateString()}</span>
                            ) : (
                              <span className="text-gray-500">-</span>
                            )}
                          </td>
                          <td className="py-3">
                            {(payment.status === 'pending' || payment.status === 'awaiting_confirmation') && (
                              <button
                                onClick={() => cancelPaymentMutation.mutate(payment.id)}
                                className="text-xs bg-red-600 hover:bg-red-700 px-2 py-1 rounded"
                              >
                                Cancel
                              </button>
                            )}
                          </td>
                        </tr>
                      ))}
                      {(!boosterPaymentsData?.data?.payments || boosterPaymentsData.data.payments.length === 0) && (
                        <tr>
                          <td colSpan={6} className="py-8 text-center text-gray-400">
                            No payments yet
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>
        )}

        {/* Advertiser Pays Tab */}
        {activeTab === 'advertiser-pays' && (
          <div className="space-y-4 sm:space-y-6">
            {/* Unpaid Advertiser Earnings - Priority */}
            <div className="card p-4 sm:p-6">
              <h2 className="text-lg sm:text-xl font-bold mb-4">Unpaid Advertiser Earnings (30% cut)</h2>
              {advertiserEarningsLoading ? (
                <div className="text-center py-4 text-gray-400">Loading...</div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full">
                    <thead>
                      <tr className="text-left text-gray-400 border-b border-gray-700">
                        <th className="pb-3 pr-4">Advertiser</th>
                        <th className="pb-3 pr-4">Completed Orders</th>
                        <th className="pb-3 pr-4">Total Earned</th>
                        <th className="pb-3 pr-4">Already Paid</th>
                        <th className="pb-3 pr-4">Unpaid</th>
                        <th className="pb-3">Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {advertiserEarningsData?.data?.advertisers?.map((advertiser: any) => (
                        <tr key={advertiser.id} className="border-b border-gray-800">
                          <td className="py-3 pr-4">{advertiser.discord_username}</td>
                          <td className="py-3 pr-4">{advertiser.completed_orders}</td>
                          <td className="py-3 pr-4 text-wow-gold">{advertiser.total_earnings?.toLocaleString()}g</td>
                          <td className="py-3 pr-4 text-green-400">{advertiser.total_paid?.toLocaleString()}g</td>
                          <td className="py-3 pr-4 text-yellow-400 font-bold">{advertiser.unpaid?.toLocaleString()}g</td>
                          <td className="py-3">
                            {advertiser.unpaid > 0 && (
                              <button
                                onClick={() => setInitiatingAdvertiserPayment(advertiser)}
                                className="btn btn-primary text-sm"
                              >
                                Pay
                              </button>
                            )}
                          </td>
                        </tr>
                      ))}
                      {(!advertiserEarningsData?.data?.advertisers || advertiserEarningsData?.data?.advertisers?.length === 0) && (
                        <tr>
                          <td colSpan={6} className="py-8 text-center text-gray-400">
                            No advertiser earnings yet
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              )}
            </div>

            {/* Payment History */}
            <div className="card p-4 sm:p-6">
              <h2 className="text-lg sm:text-xl font-bold mb-4">Advertiser Payment History (Last 20)</h2>
              {advertiserPaymentsLoading ? (
                <div className="text-center py-4 text-gray-400">Loading...</div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full">
                    <thead>
                      <tr className="text-left text-gray-400 border-b border-gray-700">
                        <th className="pb-3 pr-4">Advertiser</th>
                        <th className="pb-3 pr-4">Amount</th>
                        <th className="pb-3 pr-4">Status</th>
                        <th className="pb-3 pr-4">Initiated</th>
                        <th className="pb-3 pr-4">Confirmed</th>
                        <th className="pb-3">Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {advertiserPaymentsData?.data?.payments?.slice(0, 20).map((payment: AdvertiserPayment) => (
                        <tr key={payment.id} className="border-b border-gray-800">
                          <td className="py-3 pr-4">{(payment as any).advertiser_name || 'Unknown'}</td>
                          <td className="py-3 pr-4 text-wow-gold font-bold">{payment.amount?.toLocaleString()}g</td>
                          <td className="py-3 pr-4">
                            <span className={`px-2 py-1 rounded text-xs ${
                              payment.status === 'confirmed' ? 'bg-green-500/20 text-green-400' :
                              payment.status === 'awaiting_confirmation' ? 'bg-yellow-500/20 text-yellow-400' :
                              payment.status === 'pending' ? 'bg-blue-500/20 text-blue-400' :
                              payment.status === 'expired' ? 'bg-red-500/20 text-red-400' :
                              'bg-gray-500/20 text-gray-400'
                            }`}>
                              {payment.status === 'awaiting_confirmation' ? 'Awaiting Advertiser' : payment.status}
                            </span>
                          </td>
                          <td className="py-3 pr-4 text-sm text-gray-400">
                            {new Date(payment.created_at).toLocaleDateString()}
                          </td>
                          <td className="py-3 pr-4 text-sm">
                            {payment.confirmed_at ? (
                              <span className="text-green-400">{new Date(payment.confirmed_at).toLocaleDateString()}</span>
                            ) : (
                              <span className="text-gray-500">-</span>
                            )}
                          </td>
                          <td className="py-3">
                            {payment.status === 'pending' && (
                              <button
                                onClick={() => cancelAdvertiserPaymentMutation.mutate(payment.id)}
                                className="text-red-400 hover:text-red-300 text-sm"
                              >
                                Cancel
                              </button>
                            )}
                          </td>
                        </tr>
                      ))}
                      {(!advertiserPaymentsData?.data?.payments || advertiserPaymentsData?.data?.payments?.length === 0) && (
                        <tr>
                          <td colSpan={6} className="py-8 text-center text-gray-400">
                            No advertiser payments yet
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              )}
            </div>

            {/* Initiate Advertiser Payment Modal */}
            {initiatingAdvertiserPayment && (
              <div className="fixed inset-0 bg-black/80 flex items-center justify-center z-50 p-4">
                <div className="card p-6 max-w-md w-full max-h-[90vh] overflow-y-auto">
                  <h3 className="text-xl font-bold mb-4">Pay Advertiser: {initiatingAdvertiserPayment.discord_username}</h3>

                  {!generatedAdvertiserPaymentCode ? (
                    <form onSubmit={(e) => {
                      e.preventDefault()
                      const form = e.target as HTMLFormElement
                      const amount = parseInt((form.elements.namedItem('amount') as HTMLInputElement).value)
                      initiateAdvertiserPaymentMutation.mutate({
                        advertiser_id: initiatingAdvertiserPayment.id,
                        amount,
                        notes: `Payment to ${initiatingAdvertiserPayment.discord_username}`,
                      })
                    }}>
                      <div className="space-y-4">
                        <div>
                          <label className="block text-sm text-gray-400 mb-2">Unpaid Amount</label>
                          <div className="text-2xl font-bold text-wow-gold">{initiatingAdvertiserPayment.unpaid?.toLocaleString()}g</div>
                        </div>
                        <div>
                          <label className="block text-sm text-gray-400 mb-2">Amount to Pay</label>
                          <input
                            type="number"
                            name="amount"
                            defaultValue={initiatingAdvertiserPayment.unpaid}
                            max={initiatingAdvertiserPayment.unpaid}
                            min={1}
                            className="input w-full"
                            required
                          />
                        </div>
                        <div className="flex gap-2">
                          <button
                            type="submit"
                            className="btn btn-primary flex-1"
                            disabled={initiateAdvertiserPaymentMutation.isPending}
                          >
                            {initiateAdvertiserPaymentMutation.isPending ? 'Generating...' : 'Generate Code'}
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              setInitiatingAdvertiserPayment(null)
                              setGeneratedAdvertiserPaymentCode(null)
                            }}
                            className="btn flex-1"
                          >
                            Cancel
                          </button>
                        </div>
                      </div>
                    </form>
                  ) : (
                    <div className="space-y-4">
                      <div className="bg-wow-accent p-4 rounded text-center">
                        <div className="text-sm text-gray-400 mb-2">Payment Code for Advertiser</div>
                        <div className="text-3xl font-bold text-wow-gold tracking-wider">{generatedAdvertiserPaymentCode}</div>
                        <div className="text-sm text-gray-400 mt-2">
                          Send this code to the advertiser after completing the gold trade
                        </div>
                      </div>
                      <div className="text-sm text-gray-400">
                        <p>1. Trade the gold to the advertiser in-game</p>
                        <p>2. Tell them to confirm with: <code className="bg-wow-accent px-1 rounded">/confirm-payment {generatedAdvertiserPaymentCode}</code></p>
                        <p>3. Or confirm on the Advertiser Dashboard</p>
                      </div>
                      <div className="flex gap-2">
                        <button
                          onClick={() => {
                            const paymentId = initiateAdvertiserPaymentMutation.data?.data?.id
                            if (paymentId) {
                              markAdvertiserPaymentSentMutation.mutate(paymentId)
                            }
                          }}
                          className="btn btn-primary flex-1"
                          disabled={markAdvertiserPaymentSentMutation.isPending}
                        >
                          {markAdvertiserPaymentSentMutation.isPending ? 'Marking...' : 'Mark as Sent'}
                        </button>
                        <button
                          onClick={() => {
                            setInitiatingAdvertiserPayment(null)
                            setGeneratedAdvertiserPaymentCode(null)
                          }}
                          className="btn flex-1"
                        >
                          Close
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              </div>
            )}
          </div>
        )}

        {/* Applications Tab */}
        {activeTab === 'applications' && (
          <div className="space-y-4 sm:space-y-6">
            {/* Application Stats */}
            {applicationStatsData?.data && (
              <div className="grid grid-cols-2 md:grid-cols-5 gap-3 sm:gap-4">
                <div className="card p-4 sm:p-6">
                  <div className="text-lg sm:text-2xl font-bold text-yellow-400">
                    {applicationStatsData.data.pending || 0}
                  </div>
                  <div className="text-gray-400 text-xs sm:text-sm">Pending</div>
                </div>
                <div className="card p-4 sm:p-6">
                  <div className="text-lg sm:text-2xl font-bold text-blue-400">
                    {applicationStatsData.data.reviewing || 0}
                  </div>
                  <div className="text-gray-400 text-xs sm:text-sm">Reviewing</div>
                </div>
                <div className="card p-4 sm:p-6">
                  <div className="text-lg sm:text-2xl font-bold text-green-400">
                    {applicationStatsData.data.approved || 0}
                  </div>
                  <div className="text-gray-400 text-xs sm:text-sm">Approved</div>
                </div>
                <div className="card p-4 sm:p-6">
                  <div className="text-lg sm:text-2xl font-bold text-red-400">
                    {applicationStatsData.data.rejected || 0}
                  </div>
                  <div className="text-gray-400 text-xs sm:text-sm">Rejected</div>
                </div>
                <div className="card p-4 sm:p-6">
                  <div className="text-lg sm:text-2xl font-bold text-wow-gold">
                    {applicationStatsData.data.total || 0}
                  </div>
                  <div className="text-gray-400 text-xs sm:text-sm">Total</div>
                </div>
              </div>
            )}

            {/* Applications List */}
            <div className="card p-4 sm:p-6">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
                <h2 className="text-lg sm:text-xl font-bold">Booster Applications</h2>
                <select
                  value={applicationStatusFilter}
                  onChange={(e) => setApplicationStatusFilter(e.target.value)}
                  className="select w-full sm:w-40"
                >
                  <option value="">All Status</option>
                  <option value="pending">Pending</option>
                  <option value="reviewing">Reviewing</option>
                  <option value="approved">Approved</option>
                  <option value="rejected">Rejected</option>
                </select>
              </div>

              {applicationsLoading ? (
                <div className="text-center py-8 text-gray-400">Loading...</div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full">
                    <thead>
                      <tr className="text-left text-gray-400 border-b border-gray-700">
                        <th className="pb-3 pr-4">Discord</th>
                        <th className="pb-3 pr-4">Character</th>
                        <th className="pb-3 pr-4">Specialties</th>
                        <th className="pb-3 pr-4">Hours/Week</th>
                        <th className="pb-3 pr-4">Status</th>
                        <th className="pb-3 pr-4">Date</th>
                        <th className="pb-3">Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(applicationsData?.data || []).map((app: BoosterApplication) => (
                        <tr key={app.id} className="border-b border-gray-800">
                          <td className="py-4 pr-4">
                            <div className="font-medium">{app.discord_username}</div>
                            <div className="text-xs text-gray-500">{app.discord_id}</div>
                          </td>
                          <td className="py-4 pr-4">
                            <div>{app.character_name}-{app.character_realm}</div>
                            <div className="text-xs text-gray-500">{app.region}</div>
                          </td>
                          <td className="py-4 pr-4">
                            <div className="flex flex-wrap gap-1">
                              {app.specialties.slice(0, 2).map((s) => (
                                <span key={s} className="text-xs bg-wow-accent px-2 py-1 rounded">
                                  {s.replace('_', ' ')}
                                </span>
                              ))}
                              {app.specialties.length > 2 && (
                                <span className="text-xs text-gray-400">+{app.specialties.length - 2}</span>
                              )}
                            </div>
                          </td>
                          <td className="py-4 pr-4">{app.hours_per_week}h</td>
                          <td className="py-4 pr-4">
                            <span className={`px-2 py-1 rounded text-xs ${
                              app.status === 'pending' ? 'bg-yellow-400/20 text-yellow-400' :
                              app.status === 'reviewing' ? 'bg-blue-400/20 text-blue-400' :
                              app.status === 'approved' ? 'bg-green-400/20 text-green-400' :
                              'bg-red-400/20 text-red-400'
                            }`}>
                              {app.status}
                            </span>
                          </td>
                          <td className="py-4 pr-4 text-sm text-gray-400">
                            {formatDate(app.created_at)}
                          </td>
                          <td className="py-4">
                            <div className="flex gap-2">
                              <button
                                onClick={() => setReviewingApplication(app)}
                                className="text-xs bg-blue-600 hover:bg-blue-700 px-3 py-1 rounded"
                              >
                                Review
                              </button>
                              <button
                                onClick={() => {
                                  if (confirm('Delete this application? This cannot be undone.')) {
                                    deleteApplicationMutation.mutate(app.id)
                                  }
                                }}
                                disabled={deleteApplicationMutation.isPending}
                                className="text-xs bg-red-600 hover:bg-red-700 px-3 py-1 rounded disabled:opacity-50"
                              >
                                Delete
                              </button>
                            </div>
                          </td>
                        </tr>
                      ))}
                      {(!applicationsData?.data || applicationsData.data.length === 0) && (
                        <tr>
                          <td colSpan={7} className="py-8 text-center text-gray-400">
                            No applications found
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              )}
            </div>

            {/* Advertiser Applications Section */}
            {advertiserApplicationStatsData?.data && (
              <div className="grid grid-cols-2 md:grid-cols-5 gap-3 sm:gap-4">
                <div className="card p-4 sm:p-6">
                  <div className="text-lg sm:text-2xl font-bold text-yellow-400">
                    {advertiserApplicationStatsData.data.pending || 0}
                  </div>
                  <div className="text-gray-400 text-xs sm:text-sm">Pending</div>
                </div>
                <div className="card p-4 sm:p-6">
                  <div className="text-lg sm:text-2xl font-bold text-blue-400">
                    {advertiserApplicationStatsData.data.reviewing || 0}
                  </div>
                  <div className="text-gray-400 text-xs sm:text-sm">Reviewing</div>
                </div>
                <div className="card p-4 sm:p-6">
                  <div className="text-lg sm:text-2xl font-bold text-green-400">
                    {advertiserApplicationStatsData.data.approved || 0}
                  </div>
                  <div className="text-gray-400 text-xs sm:text-sm">Approved</div>
                </div>
                <div className="card p-4 sm:p-6">
                  <div className="text-lg sm:text-2xl font-bold text-red-400">
                    {advertiserApplicationStatsData.data.rejected || 0}
                  </div>
                  <div className="text-gray-400 text-xs sm:text-sm">Rejected</div>
                </div>
                <div className="card p-4 sm:p-6">
                  <div className="text-lg sm:text-2xl font-bold text-purple-400">
                    {advertiserApplicationStatsData.data.total || 0}
                  </div>
                  <div className="text-gray-400 text-xs sm:text-sm">Total</div>
                </div>
              </div>
            )}

            <div className="card p-4 sm:p-6">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
                <h2 className="text-lg sm:text-xl font-bold">Advertiser Applications</h2>
                <select
                  value={advertiserApplicationStatusFilter}
                  onChange={(e) => setAdvertiserApplicationStatusFilter(e.target.value)}
                  className="select w-full sm:w-40"
                >
                  <option value="">All Status</option>
                  <option value="pending">Pending</option>
                  <option value="reviewing">Reviewing</option>
                  <option value="approved">Approved</option>
                  <option value="rejected">Rejected</option>
                </select>
              </div>

              {advertiserApplicationsLoading ? (
                <div className="text-center py-8 text-gray-400">Loading...</div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full">
                    <thead>
                      <tr className="text-left text-gray-400 border-b border-gray-700">
                        <th className="pb-3 pr-4">Discord</th>
                        <th className="pb-3 pr-4">Character</th>
                        <th className="pb-3 pr-4">Experience</th>
                        <th className="pb-3 pr-4">Languages</th>
                        <th className="pb-3 pr-4">Status</th>
                        <th className="pb-3 pr-4">Date</th>
                        <th className="pb-3">Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(advertiserApplicationsData?.data || []).map((app: AdvertiserApplication) => (
                        <tr key={app.id} className="border-b border-gray-800">
                          <td className="py-4 pr-4">
                            <div className="font-medium">{app.discord_username}</div>
                            <div className="text-xs text-gray-500">{app.discord_id}</div>
                          </td>
                          <td className="py-4 pr-4">
                            <div>{app.character_name}-{app.character_realm}</div>
                            <div className="text-xs text-gray-500">{app.region}</div>
                          </td>
                          <td className="py-4 pr-4">
                            <span className="text-xs bg-wow-accent px-2 py-1 rounded capitalize">
                              {app.experience_level.replace('_', ' ')}
                            </span>
                          </td>
                          <td className="py-4 pr-4">
                            <div className="flex flex-wrap gap-1">
                              {app.languages.slice(0, 2).map((lang) => (
                                <span key={lang} className="text-xs bg-blue-600/30 px-2 py-1 rounded">
                                  {lang}
                                </span>
                              ))}
                              {app.languages.length > 2 && (
                                <span className="text-xs text-gray-400">+{app.languages.length - 2}</span>
                              )}
                            </div>
                          </td>
                          <td className="py-4 pr-4">
                            <span className={`px-2 py-1 rounded text-xs ${
                              app.status === 'pending' ? 'bg-yellow-400/20 text-yellow-400' :
                              app.status === 'reviewing' ? 'bg-blue-400/20 text-blue-400' :
                              app.status === 'approved' ? 'bg-green-400/20 text-green-400' :
                              'bg-red-400/20 text-red-400'
                            }`}>
                              {app.status}
                            </span>
                          </td>
                          <td className="py-4 pr-4 text-sm text-gray-400">
                            {formatDate(app.created_at)}
                          </td>
                          <td className="py-4">
                            <div className="flex gap-2">
                              <button
                                onClick={() => setReviewingAdvertiserApplication(app)}
                                className="text-xs bg-blue-600 hover:bg-blue-700 px-3 py-1 rounded"
                              >
                                Review
                              </button>
                              <button
                                onClick={() => {
                                  if (confirm('Delete this application? This cannot be undone.')) {
                                    deleteAdvertiserApplicationMutation.mutate(app.id)
                                  }
                                }}
                                disabled={deleteAdvertiserApplicationMutation.isPending}
                                className="text-xs bg-red-600 hover:bg-red-700 px-3 py-1 rounded disabled:opacity-50"
                              >
                                Delete
                              </button>
                            </div>
                          </td>
                        </tr>
                      ))}
                      {(!advertiserApplicationsData?.data || advertiserApplicationsData.data.length === 0) && (
                        <tr>
                          <td colSpan={7} className="py-8 text-center text-gray-400">
                            No advertiser applications found
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>
        )}

        {/* Reviews Tab */}
        {activeTab === 'reviews' && (
          <div className="space-y-4 sm:space-y-6">
            {/* Review Stats */}
            {reviewsData?.data?.stats && (
              <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-3 sm:gap-4">
                <div className="card p-4 sm:p-6">
                  <div className="text-lg sm:text-2xl font-bold text-wow-gold">
                    {reviewsData.data.stats.total_reviews}
                  </div>
                  <div className="text-gray-400 text-xs sm:text-sm">Total Reviews</div>
                </div>
                <div className="card p-4 sm:p-6">
                  <div className="text-lg sm:text-2xl font-bold text-yellow-400">
                    {reviewsData.data.stats.average_rating.toFixed(1)}
                  </div>
                  <div className="text-gray-400 text-xs sm:text-sm">Avg Rating</div>
                </div>
                <div className="card p-4 sm:p-6">
                  <div className="text-lg sm:text-2xl font-bold text-blue-400">
                    {reviewsData.data.stats.average_communication.toFixed(1)}
                  </div>
                  <div className="text-gray-400 text-xs sm:text-sm">Communication</div>
                </div>
                <div className="card p-4 sm:p-6">
                  <div className="text-lg sm:text-2xl font-bold text-green-400">
                    {reviewsData.data.stats.average_speed.toFixed(1)}
                  </div>
                  <div className="text-gray-400 text-xs sm:text-sm">Speed</div>
                </div>
                <div className="card p-4 sm:p-6">
                  <div className="text-lg sm:text-2xl font-bold text-purple-400">
                    {reviewsData.data.stats.average_skill.toFixed(1)}
                  </div>
                  <div className="text-gray-400 text-xs sm:text-sm">Skill</div>
                </div>
                <div className="card p-4 sm:p-6">
                  <div className="text-lg sm:text-2xl font-bold text-green-400">
                    {reviewsData.data.stats.recommend_rate.toFixed(0)}%
                  </div>
                  <div className="text-gray-400 text-xs sm:text-sm">Would Recommend</div>
                </div>
              </div>
            )}

            {/* Rating Distribution */}
            {reviewsData?.data?.stats?.rating_distribution && (
              <div className="card p-4 sm:p-6">
                <h3 className="text-base sm:text-lg font-bold mb-4">Rating Distribution</h3>
                <div className="space-y-2">
                  {[5, 4, 3, 2, 1].map((rating) => {
                    const count = reviewsData.data.stats.rating_distribution[rating] || 0
                    const total = reviewsData.data.stats.total_reviews || 1
                    const percentage = (count / total) * 100
                    return (
                      <div key={rating} className="flex items-center gap-3">
                        <div className="w-8 text-sm text-gray-400">{rating}</div>
                        <div className="flex-1 bg-gray-700 rounded-full h-4">
                          <div
                            className="bg-wow-gold h-4 rounded-full transition-all"
                            style={{ width: `${percentage}%` }}
                          />
                        </div>
                        <div className="w-12 text-sm text-gray-400 text-right">{count}</div>
                      </div>
                    )
                  })}
                </div>
              </div>
            )}

            {/* Reviews List */}
            <div className="card p-4 sm:p-6">
              <h2 className="text-lg sm:text-xl font-bold mb-4">Customer Feedback</h2>
              {reviewsLoading ? (
                <div className="text-center py-8 text-gray-400">Loading...</div>
              ) : (
                <div className="space-y-4">
                  {(reviewsData?.data?.reviews || []).map((review: AdminReview) => (
                    <div key={review.id} className="bg-wow-accent rounded-lg p-4">
                      <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3 mb-3">
                        <div className="flex items-center gap-3">
                          {review.customer_avatar && (
                            <img
                              src={review.customer_avatar}
                              alt={review.customer_name}
                              className="w-10 h-10 rounded-full"
                            />
                          )}
                          <div>
                            <div className="font-medium">{review.customer_name}</div>
                            <div className="text-xs text-gray-400">
                              Order: {review.order_number || 'N/A'} | {review.service_name}
                            </div>
                          </div>
                        </div>
                        <div className="flex items-center gap-2">
                          <div className="flex">
                            {[1, 2, 3, 4, 5].map((star) => (
                              <span key={star} className="text-lg">
                                {star <= review.rating ? '⭐' : '☆'}
                              </span>
                            ))}
                          </div>
                          <span className={`text-xs px-2 py-1 rounded ${
                            review.is_public ? 'bg-green-500/20 text-green-400' : 'bg-gray-600/20 text-gray-400'
                          }`}>
                            {review.is_public ? 'Public' : 'Private'}
                          </span>
                        </div>
                      </div>

                      {/* Detailed Ratings */}
                      {(review.communication_rating || review.speed_rating || review.skill_rating) && (
                        <div className="flex flex-wrap gap-4 mb-3 text-sm">
                          {review.communication_rating && (
                            <div className="text-gray-400">
                              Communication: <span className="text-blue-400">{review.communication_rating}/5</span>
                            </div>
                          )}
                          {review.speed_rating && (
                            <div className="text-gray-400">
                              Speed: <span className="text-green-400">{review.speed_rating}/5</span>
                            </div>
                          )}
                          {review.skill_rating && (
                            <div className="text-gray-400">
                              Skill: <span className="text-purple-400">{review.skill_rating}/5</span>
                            </div>
                          )}
                          {review.would_recommend !== null && (
                            <div className="text-gray-400">
                              Would Recommend: <span className={review.would_recommend ? 'text-green-400' : 'text-red-400'}>
                                {review.would_recommend ? 'Yes' : 'No'}
                              </span>
                            </div>
                          )}
                        </div>
                      )}

                      {/* Comment */}
                      {review.comment && (
                        <p className="text-gray-300 text-sm bg-midnight-void/50 rounded p-3 mb-3">
                          "{review.comment}"
                        </p>
                      )}

                      {/* Booster & Date */}
                      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-gray-500">
                        <div className="flex items-center gap-2">
                          {review.booster_name && (
                            <>
                              <span>Booster:</span>
                              {review.booster_avatar && (
                                <img
                                  src={review.booster_avatar}
                                  alt={review.booster_name}
                                  className="w-5 h-5 rounded-full"
                                />
                              )}
                              <span className="text-blue-400">{review.booster_name}</span>
                            </>
                          )}
                        </div>
                        <div>
                          {new Date(review.created_at).toLocaleDateString('en-US', {
                            month: 'short',
                            day: 'numeric',
                            year: 'numeric',
                          })}
                        </div>
                      </div>
                    </div>
                  ))}
                  {(!reviewsData?.data?.reviews || reviewsData.data.reviews.length === 0) && (
                    <div className="text-center py-8 text-gray-400">
                      No reviews yet
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>
        )}

        {/* Users Tab */}
        {activeTab === 'users' && (
          <div className="card p-4 sm:p-6">
            <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4 mb-6">
              <h2 className="text-lg sm:text-xl font-bold">Users ({filteredUsers.length})</h2>
              <div className="flex flex-wrap gap-2 w-full sm:w-auto">
                <input
                  type="text"
                  placeholder="Search by name or Discord ID..."
                  value={userSearch}
                  onChange={(e) => setUserSearch(e.target.value)}
                  className="input text-sm flex-1 sm:flex-none sm:w-64"
                />
                <select
                  value={userRoleFilter}
                  onChange={(e) => setUserRoleFilter(e.target.value)}
                  className="select text-sm"
                >
                  <option value="">All Roles</option>
                  <option value="admin">Admin</option>
                  <option value="booster">Booster</option>
                  <option value="advertiser">Advertiser</option>
                  <option value="customer">Customer</option>
                </select>
              </div>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full">
                <thead>
                  <tr className="text-left text-gray-400 border-b border-gray-700">
                    <th className="pb-3 pr-4">User</th>
                    <th className="pb-3 pr-4">Discord ID</th>
                    <th className="pb-3 pr-4">Role</th>
                    <th className="pb-3 pr-4">Status</th>
                    <th className="pb-3 pr-4">Joined</th>
                    <th className="pb-3 pr-4 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredUsers.map((u) => (
                    <tr key={u.id} className={`border-b border-gray-800 ${u.is_banned ? 'opacity-50' : ''}`}>
                      <td className="py-4 pr-4">
                        <div className="flex items-center space-x-2">
                          {u.discord_avatar && (
                            <img src={u.discord_avatar} alt="" className="w-8 h-8 rounded-full" />
                          )}
                          <div>
                            <span className="block">{u.discord_username}</span>
                            {u.is_guild_member && (
                              <span className="text-xs text-green-400">Guild Member</span>
                            )}
                          </div>
                        </div>
                      </td>
                      <td className="py-4 pr-4 font-mono text-sm">{u.discord_id}</td>
                      <td className="py-4 pr-4">
                        <span className={`px-2 py-1 rounded text-sm ${
                          u.role === 'admin' ? 'bg-red-500/20 text-red-400' :
                          u.role === 'booster' ? 'bg-blue-500/20 text-blue-400' :
                          u.role === 'advertiser' ? 'bg-purple-500/20 text-purple-400' :
                          'bg-gray-500/20 text-gray-400'
                        }`}>
                          {u.role}
                        </span>
                      </td>
                      <td className="py-4 pr-4">
                        {u.is_banned ? (
                          <span className="px-2 py-1 rounded text-sm bg-red-500/20 text-red-400">
                            Banned
                          </span>
                        ) : (
                          <span className="px-2 py-1 rounded text-sm bg-green-500/20 text-green-400">
                            Active
                          </span>
                        )}
                      </td>
                      <td className="py-4 pr-4 text-gray-400">{formatDate(u.created_at)}</td>
                      <td className="py-4 pr-4 text-right">
                        <div className="relative inline-block">
                          <button
                            onClick={() => setSelectedUserForAction(selectedUserForAction?.id === u.id ? null : u)}
                            className="p-2 hover:bg-gray-700 rounded transition-colors"
                            disabled={u.role === 'admin'}
                          >
                            <svg className="w-5 h-5" fill="currentColor" viewBox="0 0 20 20">
                              <path d="M10 6a2 2 0 110-4 2 2 0 010 4zM10 12a2 2 0 110-4 2 2 0 010 4zM10 18a2 2 0 110-4 2 2 0 010 4z" />
                            </svg>
                          </button>
                          {selectedUserForAction?.id === u.id && u.role !== 'admin' && (
                            <div className="absolute right-0 mt-2 w-48 bg-midnight-elevated rounded-lg shadow-xl border border-gray-700 z-50">
                              <div className="py-1">
                                <button
                                  onClick={() => updateUserRoleMutation.mutate({ id: u.id, role: u.role === 'booster' ? 'customer' : 'booster' })}
                                  className="w-full px-4 py-2 text-left text-sm hover:bg-gray-700 flex items-center gap-2"
                                >
                                  <span className="text-blue-400">↔</span>
                                  {u.role === 'booster' ? 'Demote to Customer' : 'Promote to Booster'}
                                </button>
                                <button
                                  onClick={() => {
                                    if (u.is_banned) {
                                      banUserMutation.mutate({ id: u.id, ban: false })
                                    } else {
                                      setShowBanModal(true)
                                    }
                                  }}
                                  className="w-full px-4 py-2 text-left text-sm hover:bg-gray-700 flex items-center gap-2"
                                >
                                  <span className={u.is_banned ? 'text-green-400' : 'text-yellow-400'}>
                                    {u.is_banned ? '✓' : '⛔'}
                                  </span>
                                  {u.is_banned ? 'Unban User' : 'Ban User'}
                                </button>
                                <button
                                  onClick={() => {
                                    if (confirm(`Are you sure you want to delete ${u.discord_username}? This cannot be undone.`)) {
                                      deleteUserMutation.mutate(u.id)
                                    }
                                  }}
                                  className="w-full px-4 py-2 text-left text-sm hover:bg-gray-700 text-red-400 flex items-center gap-2"
                                >
                                  <span>🗑</span>
                                  Delete User
                                </button>
                              </div>
                            </div>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                  {filteredUsers.length === 0 && (
                    <tr>
                      <td colSpan={6} className="py-8 text-center text-gray-400">
                        {userSearch || userRoleFilter ? 'No users match your search' : 'No users found'}
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {/* Ban User Modal */}
        {showBanModal && selectedUserForAction && (
          <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
            <div className="bg-midnight-elevated rounded-lg p-6 max-w-md w-full">
              <h3 className="text-xl font-bold mb-4">Ban User</h3>
              <p className="text-gray-400 mb-4">
                Are you sure you want to ban <span className="text-white font-semibold">{selectedUserForAction.discord_username}</span>?
              </p>
              <div className="mb-4">
                <label className="block text-sm text-gray-400 mb-2">Ban Reason (optional)</label>
                <textarea
                  value={banReason}
                  onChange={(e) => setBanReason(e.target.value)}
                  className="input w-full h-24 resize-none"
                  placeholder="Enter reason for ban..."
                />
              </div>
              <div className="flex gap-3 justify-end">
                <button
                  onClick={() => {
                    setShowBanModal(false)
                    setBanReason('')
                    setSelectedUserForAction(null)
                  }}
                  className="btn-secondary"
                >
                  Cancel
                </button>
                <button
                  onClick={() => banUserMutation.mutate({
                    id: selectedUserForAction.id,
                    ban: true,
                    reason: banReason || undefined
                  })}
                  className="btn-primary bg-red-600 hover:bg-red-700"
                  disabled={banUserMutation.isPending}
                >
                  {banUserMutation.isPending ? 'Banning...' : 'Ban User'}
                </button>
              </div>
            </div>
          </div>
        )}

        {/* Service Import Modal */}
        {showServiceImport && (
          <div className="fixed inset-0 bg-black/90 flex items-center justify-center z-50 p-4">
            <div className="bg-[#12111f] border border-gray-600 rounded-lg p-6 max-w-2xl w-full max-h-[90vh] overflow-y-auto shadow-2xl">
              <div className="flex justify-between items-center mb-4">
                <h3 className="text-xl font-bold">Import Services</h3>
                <button
                  onClick={() => {
                    setShowServiceImport(false)
                    setServiceImportResult(null)
                  }}
                  className="text-gray-400 hover:text-white text-2xl"
                >
                  &times;
                </button>
              </div>

              <div className="space-y-4">
                {/* Instructions */}
                <div className="bg-wow-accent/20 rounded-lg p-4">
                  <h4 className="font-medium mb-2">JSON Format</h4>
                  <p className="text-sm text-gray-400 mb-2">
                    Upload a JSON file with a "services" array. Each service should have:
                  </p>
                  <ul className="text-sm text-gray-400 list-disc list-inside space-y-1">
                    <li><span className="text-white">name</span> - Service name (required)</li>
                    <li><span className="text-white">category</span> - MYTHIC_PLUS, RAID, PVP, LEVELING, ACHIEVEMENT</li>
                    <li><span className="text-white">description</span> - Service description</li>
                    <li><span className="text-white">price_eu, price_us, price_kr, price_tw</span> - Prices in gold</li>
                    <li><span className="text-white">options</span> - Array of service options (optional)</li>
                  </ul>
                  <button
                    onClick={async () => {
                      try {
                        const res = await servicesApi.getImportTemplate()
                        const blob = new Blob([JSON.stringify(res.data, null, 2)], { type: 'application/json' })
                        const url = URL.createObjectURL(blob)
                        const a = document.createElement('a')
                        a.href = url
                        a.download = 'services_template.json'
                        a.click()
                        URL.revokeObjectURL(url)
                      } catch (err) {
                        console.error(err)
                      }
                    }}
                    className="btn-secondary text-sm mt-3"
                  >
                    Download Template
                  </button>
                </div>

                {/* Upload Section */}
                <div className="grid md:grid-cols-2 gap-4">
                  <div>
                    <h4 className="font-medium mb-2">Add New Services Only</h4>
                    <div
                      onClick={() => serviceImportRef.current?.click()}
                      className="border-2 border-dashed border-gray-600 rounded-lg p-6 text-center cursor-pointer hover:border-wow-gold transition-colors"
                    >
                      <input
                        ref={serviceImportRef}
                        type="file"
                        accept=".json"
                        onChange={(e) => handleServiceImportFile(e, false)}
                        className="hidden"
                      />
                      <div className="text-3xl mb-2">📄</div>
                      <div className="text-gray-400 text-sm">Click to upload JSON</div>
                      <div className="text-xs text-gray-500 mt-1">Skips existing services</div>
                    </div>
                  </div>
                  <div>
                    <h4 className="font-medium mb-2">Update Existing Services</h4>
                    <div
                      onClick={() => {
                        const input = document.createElement('input')
                        input.type = 'file'
                        input.accept = '.json'
                        input.onchange = (e) => handleServiceImportFile(e as any, true)
                        input.click()
                      }}
                      className="border-2 border-dashed border-yellow-600/50 rounded-lg p-6 text-center cursor-pointer hover:border-yellow-500 transition-colors"
                    >
                      <div className="text-3xl mb-2">🔄</div>
                      <div className="text-yellow-400 text-sm">Click to upload JSON</div>
                      <div className="text-xs text-gray-500 mt-1">Updates services with matching names</div>
                    </div>
                  </div>
                </div>

                {importServicesMutation.isPending && (
                  <div className="text-center text-wow-gold py-4">Importing services...</div>
                )}

                {/* Results */}
                {serviceImportResult && (
                  <div className="bg-wow-accent/20 rounded-lg p-4">
                    <h4 className="font-medium mb-2">Import Results</h4>
                    <div className="grid grid-cols-4 gap-3 text-sm mb-3">
                      <div>
                        <div className="text-gray-400">Total</div>
                        <div className="text-white font-bold">{serviceImportResult.total}</div>
                      </div>
                      <div>
                        <div className="text-gray-400">Created</div>
                        <div className="text-green-400 font-bold">{serviceImportResult.created}</div>
                      </div>
                      <div>
                        <div className="text-gray-400">Updated</div>
                        <div className="text-blue-400 font-bold">{serviceImportResult.updated}</div>
                      </div>
                      <div>
                        <div className="text-gray-400">Skipped</div>
                        <div className="text-yellow-400 font-bold">{serviceImportResult.skipped}</div>
                      </div>
                    </div>
                    {serviceImportResult.errors?.length > 0 && (
                      <div>
                        <div className="text-sm text-red-400 mb-1">Errors:</div>
                        <div className="max-h-32 overflow-y-auto text-xs space-y-1">
                          {serviceImportResult.errors.map((err: any, i: number) => (
                            <div key={i} className="text-red-300">
                              {err.name}: {err.error}
                            </div>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </div>

              <div className="flex justify-end mt-4">
                <button
                  onClick={() => {
                    setShowServiceImport(false)
                    setServiceImportResult(null)
                  }}
                  className="btn-secondary"
                >
                  Close
                </button>
              </div>
            </div>
          </div>
        )}

        {/* Analytics Tab */}
        {activeTab === 'analytics' && (
          <div className="space-y-6">
            {/* Time Period Selector */}
            <div className="flex justify-between items-center">
              <h2 className="text-xl font-bold">Analytics & Reports</h2>
              <select
                value={analyticsDays}
                onChange={(e) => setAnalyticsDays(parseInt(e.target.value))}
                className="select"
              >
                <option value={7}>Last 7 days</option>
                <option value={30}>Last 30 days</option>
                <option value={90}>Last 90 days</option>
                <option value={180}>Last 6 months</option>
                <option value={365}>Last year</option>
              </select>
            </div>

            {/* Revenue Overview */}
            {revenueData?.data && (
              <div className="card p-6">
                <h3 className="text-lg font-bold mb-4">Revenue Overview</h3>
                <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-6">
                  <div className="bg-midnight-deep rounded-lg p-4 text-center">
                    <div className="text-2xl font-bold text-wow-gold">
                      {revenueData.data.total_revenue.toLocaleString()}g
                    </div>
                    <div className="text-xs text-gray-400">Total Revenue</div>
                  </div>
                  <div className="bg-midnight-deep rounded-lg p-4 text-center">
                    <div className="text-2xl font-bold text-blue-400">
                      {revenueData.data.total_orders}
                    </div>
                    <div className="text-xs text-gray-400">Orders</div>
                  </div>
                  <div className="bg-midnight-deep rounded-lg p-4 text-center">
                    <div className="text-2xl font-bold text-purple-400">
                      {revenueData.data.average_order_value.toLocaleString()}g
                    </div>
                    <div className="text-xs text-gray-400">Avg Order Value</div>
                  </div>
                  <div className="bg-midnight-deep rounded-lg p-4 text-center">
                    <div className={`text-2xl font-bold ${revenueData.data.revenue_change_percent >= 0 ? 'text-green-400' : 'text-red-400'}`}>
                      {revenueData.data.revenue_change_percent >= 0 ? '+' : ''}{revenueData.data.revenue_change_percent}%
                    </div>
                    <div className="text-xs text-gray-400">vs Previous Period</div>
                  </div>
                </div>

                {/* Daily Revenue Chart (simple bar chart) */}
                <div className="mt-4">
                  <h4 className="text-sm text-gray-400 mb-2">Daily Revenue</h4>
                  <div className="flex items-end h-40 gap-1 overflow-x-auto">
                    {revenueData.data.daily.slice(-30).map((day) => {
                      const maxRevenue = Math.max(...revenueData.data.daily.map(d => d.revenue))
                      const height = maxRevenue > 0 ? (day.revenue / maxRevenue) * 100 : 0
                      return (
                        <div
                          key={day.date}
                          className="flex-1 min-w-[8px] group relative"
                        >
                          <div
                            className="bg-wow-gold/80 hover:bg-wow-gold rounded-t transition-all"
                            style={{ height: `${height}%`, minHeight: day.revenue > 0 ? '4px' : '0' }}
                          />
                          <div className="opacity-0 group-hover:opacity-100 absolute bottom-full left-1/2 -translate-x-1/2 mb-1 bg-black/90 text-xs px-2 py-1 rounded whitespace-nowrap z-10">
                            {day.date}: {day.revenue.toLocaleString()}g
                          </div>
                        </div>
                      )
                    })}
                  </div>
                </div>
              </div>
            )}
            {revenueLoading && (
              <div className="card p-6 text-center text-gray-400">Loading revenue data...</div>
            )}

            {/* Service Popularity */}
            {servicePopularityData?.data && (
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
                {/* Top Services */}
                <div className="card p-6">
                  <h3 className="text-lg font-bold mb-4">Top Services</h3>
                  <div className="space-y-3">
                    {servicePopularityData.data.services.slice(0, 10).map((service, i) => (
                      <div key={service.service_id} className="flex items-center justify-between">
                        <div className="flex items-center gap-3">
                          <span className={`text-lg font-bold ${i < 3 ? 'text-wow-gold' : 'text-gray-500'}`}>
                            #{i + 1}
                          </span>
                          <div>
                            <div className="font-medium">{service.name}</div>
                            <div className="text-xs text-gray-500">{service.category}</div>
                          </div>
                        </div>
                        <div className="text-right">
                          <div className="text-sm text-wow-gold">{service.total_revenue.toLocaleString()}g</div>
                          <div className="text-xs text-gray-400">{service.total_orders} orders</div>
                        </div>
                      </div>
                    ))}
                    {servicePopularityData.data.services.length === 0 && (
                      <p className="text-gray-400 text-center py-4">No service data</p>
                    )}
                  </div>
                </div>

                {/* Category Breakdown */}
                <div className="card p-6">
                  <h3 className="text-lg font-bold mb-4">Revenue by Category</h3>
                  <div className="space-y-3">
                    {servicePopularityData.data.by_category.map((cat) => {
                      const totalRevenue = servicePopularityData.data.by_category.reduce((sum, c) => sum + c.revenue, 0)
                      const percentage = totalRevenue > 0 ? (cat.revenue / totalRevenue) * 100 : 0
                      return (
                        <div key={cat.category}>
                          <div className="flex justify-between text-sm mb-1">
                            <span className="capitalize">{cat.category.replace('_', ' ')}</span>
                            <span className="text-wow-gold">{cat.revenue.toLocaleString()}g ({cat.orders} orders)</span>
                          </div>
                          <div className="w-full bg-gray-700 rounded-full h-2">
                            <div
                              className="bg-wow-gold h-2 rounded-full transition-all"
                              style={{ width: `${percentage}%` }}
                            />
                          </div>
                        </div>
                      )
                    })}
                    {servicePopularityData.data.by_category.length === 0 && (
                      <p className="text-gray-400 text-center py-4">No category data</p>
                    )}
                  </div>
                </div>
              </div>
            )}
            {popularityLoading && (
              <div className="card p-6 text-center text-gray-400">Loading service data...</div>
            )}

            {/* Peak Hours Analysis */}
            {peakHoursData?.data && (
              <div className="card p-6">
                <h3 className="text-lg font-bold mb-4">Peak Hours Analysis</h3>
                <div className="grid grid-cols-2 gap-4 mb-6">
                  <div className="bg-midnight-deep rounded-lg p-4 text-center">
                    <div className="text-2xl">⏰</div>
                    <div className="text-xl font-bold text-wow-gold">{peakHoursData.data.peak_hour}</div>
                    <div className="text-xs text-gray-400">Busiest Hour</div>
                  </div>
                  <div className="bg-midnight-deep rounded-lg p-4 text-center">
                    <div className="text-2xl">📅</div>
                    <div className="text-xl font-bold text-wow-gold">{peakHoursData.data.peak_day}</div>
                    <div className="text-xs text-gray-400">Busiest Day</div>
                  </div>
                </div>

                {/* Hourly Distribution */}
                <h4 className="text-sm text-gray-400 mb-2">Orders by Hour</h4>
                <div className="flex items-end h-32 gap-1 mb-6">
                  {peakHoursData.data.by_hour.map((hour) => {
                    const maxOrders = Math.max(...peakHoursData.data.by_hour.map(h => h.orders))
                    const height = maxOrders > 0 ? (hour.orders / maxOrders) * 100 : 0
                    return (
                      <div
                        key={hour.hour}
                        className="flex-1 group relative"
                        title={`${hour.hour_label}: ${hour.orders} orders`}
                      >
                        <div
                          className="bg-blue-500/80 hover:bg-blue-500 rounded-t transition-all"
                          style={{ height: `${height}%`, minHeight: hour.orders > 0 ? '4px' : '0' }}
                        />
                        <div className="text-[10px] text-gray-500 text-center mt-1">
                          {hour.hour % 4 === 0 ? hour.hour_label.slice(0, 2) : ''}
                        </div>
                      </div>
                    )
                  })}
                </div>

                {/* Day of Week Distribution */}
                <h4 className="text-sm text-gray-400 mb-2">Orders by Day</h4>
                <div className="flex items-end h-24 gap-2">
                  {peakHoursData.data.by_day.map((day) => {
                    const maxOrders = Math.max(...peakHoursData.data.by_day.map(d => d.orders))
                    const height = maxOrders > 0 ? (day.orders / maxOrders) * 100 : 0
                    return (
                      <div key={day.day} className="flex-1 text-center">
                        <div
                          className="bg-purple-500/80 hover:bg-purple-500 rounded-t transition-all mx-auto"
                          style={{ height: `${height}%`, minHeight: day.orders > 0 ? '4px' : '0', width: '80%' }}
                        />
                        <div className="text-xs text-gray-400 mt-1">{day.day_name.slice(0, 3)}</div>
                        <div className="text-xs text-gray-500">{day.orders}</div>
                      </div>
                    )
                  })}
                </div>
              </div>
            )}
            {peakHoursLoading && (
              <div className="card p-6 text-center text-gray-400">Loading peak hours data...</div>
            )}

            {/* Customer Retention */}
            {retentionData?.data && (
              <div className="card p-6">
                <h3 className="text-lg font-bold mb-4">Customer Retention</h3>
                <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-6">
                  <div className="bg-midnight-deep rounded-lg p-4 text-center">
                    <div className="text-2xl font-bold text-blue-400">
                      {retentionData.data.total_customers}
                    </div>
                    <div className="text-xs text-gray-400">Total Customers</div>
                  </div>
                  <div className="bg-midnight-deep rounded-lg p-4 text-center">
                    <div className="text-2xl font-bold text-green-400">
                      {retentionData.data.return_rate}%
                    </div>
                    <div className="text-xs text-gray-400">Return Rate</div>
                  </div>
                  <div className="bg-midnight-deep rounded-lg p-4 text-center">
                    <div className="text-2xl font-bold text-wow-gold">
                      {retentionData.data.average_lifetime_value.toLocaleString()}g
                    </div>
                    <div className="text-xs text-gray-400">Avg Lifetime Value</div>
                  </div>
                  <div className="bg-midnight-deep rounded-lg p-4 text-center">
                    <div className={`text-2xl font-bold ${retentionData.data.churn_rate_30d > 50 ? 'text-red-400' : 'text-green-400'}`}>
                      {retentionData.data.churn_rate_30d}%
                    </div>
                    <div className="text-xs text-gray-400">30-Day Churn</div>
                  </div>
                </div>

                {/* Customer Segments */}
                <h4 className="text-sm text-gray-400 mb-3">Customer Segments</h4>
                <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-6">
                  <div className="bg-gray-700/50 rounded-lg p-3 text-center">
                    <div className="text-xl font-bold">{retentionData.data.segments.one_time}</div>
                    <div className="text-xs text-gray-400">One-Time</div>
                    <div className="text-[10px] text-gray-500">1 order</div>
                  </div>
                  <div className="bg-blue-500/20 rounded-lg p-3 text-center">
                    <div className="text-xl font-bold text-blue-400">{retentionData.data.segments.occasional}</div>
                    <div className="text-xs text-gray-400">Occasional</div>
                    <div className="text-[10px] text-gray-500">2-3 orders</div>
                  </div>
                  <div className="bg-purple-500/20 rounded-lg p-3 text-center">
                    <div className="text-xl font-bold text-purple-400">{retentionData.data.segments.regular}</div>
                    <div className="text-xs text-gray-400">Regular</div>
                    <div className="text-[10px] text-gray-500">4-10 orders</div>
                  </div>
                  <div className="bg-wow-gold/20 rounded-lg p-3 text-center">
                    <div className="text-xl font-bold text-wow-gold">{retentionData.data.segments.vip}</div>
                    <div className="text-xs text-gray-400">VIP</div>
                    <div className="text-[10px] text-gray-500">10+ orders</div>
                  </div>
                </div>

                {/* Cohort Analysis */}
                {retentionData.data.cohorts.length > 0 && (
                  <>
                    <h4 className="text-sm text-gray-400 mb-3">Monthly Cohort Retention</h4>
                    <div className="overflow-x-auto">
                      <table className="w-full text-sm">
                        <thead>
                          <tr className="text-left text-gray-400 border-b border-gray-700">
                            <th className="pb-2 pr-4">Cohort</th>
                            <th className="pb-2 pr-4">New Customers</th>
                            <th className="pb-2 pr-4">Returned</th>
                            <th className="pb-2">Retention Rate</th>
                          </tr>
                        </thead>
                        <tbody>
                          {retentionData.data.cohorts.map((cohort) => (
                            <tr key={cohort.cohort} className="border-b border-gray-700/50">
                              <td className="py-2 pr-4 font-medium">{cohort.cohort}</td>
                              <td className="py-2 pr-4">{cohort.new_customers}</td>
                              <td className="py-2 pr-4">{cohort.returned}</td>
                              <td className="py-2">
                                <span className={`px-2 py-1 rounded text-xs ${
                                  cohort.retention_rate >= 30 ? 'bg-green-500/20 text-green-400' :
                                  cohort.retention_rate >= 15 ? 'bg-yellow-500/20 text-yellow-400' :
                                  'bg-red-500/20 text-red-400'
                                }`}>
                                  {cohort.retention_rate}%
                                </span>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </>
                )}
              </div>
            )}
            {retentionLoading && (
              <div className="card p-6 text-center text-gray-400">Loading retention data...</div>
            )}
          </div>
        )}

        {/* Operations Tab */}
        {activeTab === 'operations' && (
          <div className="space-y-6">
            {/* SLA Overview */}
            <div className="card p-6">
              <div className="flex justify-between items-center mb-4">
                <h3 className="text-lg font-bold">SLA Monitoring</h3>
                <div className="flex items-center gap-4">
                  <select
                    value={slaDays}
                    onChange={(e) => setSLADays(parseInt(e.target.value))}
                    className="select text-sm"
                  >
                    <option value={7}>Last 7 days</option>
                    <option value={30}>Last 30 days</option>
                    <option value={90}>Last 90 days</option>
                  </select>
                  <button
                    onClick={() => setIsCreatingSLA(true)}
                    className="btn-primary text-sm"
                  >
                    + Add SLA Rule
                  </button>
                </div>
              </div>

              {/* SLA Stats */}
              {slaStatsData?.data && (
                <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-6">
                  <div className="bg-midnight-deep rounded-lg p-4 text-center">
                    <div className="text-2xl font-bold text-blue-400">{slaStatsData.data.total_orders}</div>
                    <div className="text-xs text-gray-400">Total Orders</div>
                  </div>
                  <div className="bg-midnight-deep rounded-lg p-4 text-center">
                    <div className="text-2xl font-bold text-red-400">{slaStatsData.data.total_breaches}</div>
                    <div className="text-xs text-gray-400">SLA Breaches</div>
                  </div>
                  <div className="bg-midnight-deep rounded-lg p-4 text-center">
                    <div className={`text-2xl font-bold ${slaStatsData.data.breach_rate > 10 ? 'text-red-400' : slaStatsData.data.breach_rate > 5 ? 'text-yellow-400' : 'text-green-400'}`}>
                      {slaStatsData.data.breach_rate}%
                    </div>
                    <div className="text-xs text-gray-400">Breach Rate</div>
                  </div>
                  <div className="bg-midnight-deep rounded-lg p-4 text-center">
                    <div className="text-lg font-bold text-purple-400">
                      A:{slaStatsData.data.by_type?.assignment || 0} S:{slaStatsData.data.by_type?.start || 0} C:{slaStatsData.data.by_type?.completion || 0}
                    </div>
                    <div className="text-xs text-gray-400">By Type (Assign/Start/Complete)</div>
                  </div>
                </div>
              )}
              {slaStatsLoading && <div className="text-center text-gray-400 py-4">Loading SLA stats...</div>}

              {/* SLA Configs */}
              <h4 className="text-sm font-bold text-gray-400 mb-3">Active SLA Rules</h4>
              {slaConfigsData?.data?.configs && slaConfigsData.data.configs.length > 0 ? (
                <div className="space-y-2 mb-6">
                  {slaConfigsData.data.configs.map((config: SLAConfig) => (
                    <div key={config.id} className="bg-midnight-deep rounded-lg p-3 flex items-center justify-between">
                      <div className="flex-1">
                        <span className="font-medium">
                          {config.is_global ? 'Global Default' : config.category ? `Category: ${config.category}` : `Service: ${config.service_id?.slice(0, 8)}...`}
                        </span>
                        <div className="text-xs text-gray-400 mt-1">
                          Assign: {config.max_assignment_time}min | Start: {config.max_start_time}min | Complete: {config.max_completion_time || 'N/A'}min
                        </div>
                        <div className="text-xs text-gray-500 mt-0.5">
                          Warn: {config.warning_threshold}% | Critical: {config.critical_threshold}%
                        </div>
                      </div>
                      <div className="flex items-center gap-2">
                        <button
                          onClick={() => setEditingSLAConfig(config)}
                          className="p-1.5 text-gray-400 hover:text-blue-400 hover:bg-blue-500/10 rounded transition-colors"
                          title="Edit"
                        >
                          <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M11 5H6a2 2 0 00-2 2v11a2 2 0 002 2h11a2 2 0 002-2v-5m-1.414-9.414a2 2 0 112.828 2.828L11.828 15H9v-2.828l8.586-8.586z" />
                          </svg>
                        </button>
                        <button
                          onClick={() => {
                            if (confirm('Are you sure you want to delete this SLA rule?')) {
                              deleteSLAConfigMutation.mutate(config.id)
                            }
                          }}
                          className="p-1.5 text-gray-400 hover:text-red-400 hover:bg-red-500/10 rounded transition-colors"
                          title="Delete"
                        >
                          <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16" />
                          </svg>
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-gray-500 text-sm mb-6">No SLA rules configured. Add one to start monitoring.</p>
              )}

              {/* Recent Breaches */}
              <h4 className="text-sm font-bold text-gray-400 mb-3">Recent SLA Breaches</h4>
              {slaBreachesData?.data?.breaches && slaBreachesData.data.breaches.length > 0 ? (
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="text-left text-gray-400 border-b border-gray-700">
                        <th className="pb-2 pr-4">Order</th>
                        <th className="pb-2 pr-4">Type</th>
                        <th className="pb-2 pr-4">Status</th>
                        <th className="pb-2 pr-4">Expected By</th>
                        <th className="pb-2">Over By</th>
                      </tr>
                    </thead>
                    <tbody>
                      {slaBreachesData.data.breaches.slice(0, 10).map((breach: SLABreach) => (
                        <tr key={breach.id} className="border-b border-gray-700/50">
                          <td className="py-2 pr-4 font-medium">{breach.order_number || breach.order_id.slice(0, 8)}</td>
                          <td className="py-2 pr-4 capitalize">{breach.breach_type}</td>
                          <td className="py-2 pr-4">
                            <span className={`px-2 py-1 rounded text-xs ${
                              breach.status === 'breached' ? 'bg-red-500/20 text-red-400' :
                              breach.status === 'warning' ? 'bg-yellow-500/20 text-yellow-400' :
                              'bg-green-500/20 text-green-400'
                            }`}>
                              {breach.status}
                            </span>
                          </td>
                          <td className="py-2 pr-4 text-gray-400">{new Date(breach.expected_by).toLocaleString()}</td>
                          <td className="py-2 text-red-400">{breach.time_over_minutes ? `+${breach.time_over_minutes}min` : '-'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <p className="text-gray-500 text-sm">No SLA breaches recorded.</p>
              )}
            </div>

            {/* Booster Recommendation Algorithm */}
            <div className="card p-6">
              <h3 className="text-lg font-bold mb-2">Booster Recommendation Algorithm</h3>
              <p className="text-sm text-gray-400 mb-4">
                When assigning orders, boosters are ranked using these weighted factors. Click "Assign" on any order to see recommendations.
              </p>
              {autoAssignData?.data && (
                <div>
                  <div className="grid grid-cols-2 md:grid-cols-5 gap-4 mb-4">
                    <div className="bg-midnight-deep rounded-lg p-3 text-center">
                      <div className="text-xl font-bold text-blue-400">{autoAssignData.data.weights.specialty}%</div>
                      <div className="text-xs text-gray-400">Specialty</div>
                    </div>
                    <div className="bg-midnight-deep rounded-lg p-3 text-center">
                      <div className="text-xl font-bold text-yellow-400">{autoAssignData.data.weights.rating}%</div>
                      <div className="text-xs text-gray-400">Rating</div>
                    </div>
                    <div className="bg-midnight-deep rounded-lg p-3 text-center">
                      <div className="text-xl font-bold text-green-400">{autoAssignData.data.weights.workload}%</div>
                      <div className="text-xs text-gray-400">Workload</div>
                    </div>
                    <div className="bg-midnight-deep rounded-lg p-3 text-center">
                      <div className="text-xl font-bold text-purple-400">{autoAssignData.data.weights.availability}%</div>
                      <div className="text-xs text-gray-400">Availability</div>
                    </div>
                    <div className="bg-midnight-deep rounded-lg p-3 text-center">
                      <div className="text-xl font-bold text-orange-400">{autoAssignData.data.weights.response_time}%</div>
                      <div className="text-xs text-gray-400">Response</div>
                    </div>
                  </div>

                  <div className="flex items-center gap-4 text-sm text-gray-400">
                    <span>Min Rating: {autoAssignData.data.min_rating}</span>
                    <span>Max Orders: {autoAssignData.data.max_concurrent_orders}</span>
                    <span>Fallback to Roll: {autoAssignData.data.fallback_to_roll ? 'Yes' : 'No'}</span>
                  </div>
                </div>
              )}
            </div>

            {/* Disputes Section */}
            <div className="card p-6">
              <div className="flex justify-between items-center mb-4">
                <h3 className="text-lg font-bold">Disputes</h3>
                <select
                  value={disputeStatusFilter}
                  onChange={(e) => setDisputeStatusFilter(e.target.value)}
                  className="select text-sm"
                >
                  <option value="">All Statuses</option>
                  <option value="open">Open</option>
                  <option value="under_review">Under Review</option>
                  <option value="awaiting_response">Awaiting Response</option>
                  <option value="resolved">Resolved</option>
                  <option value="escalated">Escalated</option>
                </select>
              </div>

              {/* Dispute Stats */}
              {disputeStatsData?.data && (
                <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-6">
                  <div className="bg-midnight-deep rounded-lg p-4 text-center">
                    <div className="text-2xl font-bold text-blue-400">{disputeStatsData.data.total}</div>
                    <div className="text-xs text-gray-400">Total Disputes</div>
                  </div>
                  <div className="bg-midnight-deep rounded-lg p-4 text-center">
                    <div className="text-2xl font-bold text-yellow-400">{disputeStatsData.data.open}</div>
                    <div className="text-xs text-gray-400">Open</div>
                  </div>
                  <div className="bg-midnight-deep rounded-lg p-4 text-center">
                    <div className="text-2xl font-bold text-green-400">{disputeStatsData.data.resolved}</div>
                    <div className="text-xs text-gray-400">Resolved</div>
                  </div>
                  <div className="bg-midnight-deep rounded-lg p-4 text-center">
                    <div className="text-2xl font-bold text-wow-gold">{disputeStatsData.data.resolution_rate}%</div>
                    <div className="text-xs text-gray-400">Resolution Rate</div>
                  </div>
                </div>
              )}

              {/* Disputes Table */}
              {disputesData?.data?.disputes && disputesData.data.disputes.length > 0 ? (
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="text-left text-gray-400 border-b border-gray-700">
                        <th className="pb-2 pr-4">Order</th>
                        <th className="pb-2 pr-4">Customer</th>
                        <th className="pb-2 pr-4">Category</th>
                        <th className="pb-2 pr-4">Subject</th>
                        <th className="pb-2 pr-4">Priority</th>
                        <th className="pb-2 pr-4">Status</th>
                        <th className="pb-2">Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {disputesData.data.disputes.map((dispute: Dispute) => (
                        <tr key={dispute.id} className="border-b border-gray-700/50">
                          <td className="py-2 pr-4 font-medium">{dispute.order_number || '-'}</td>
                          <td className="py-2 pr-4">{dispute.customer_name || 'Unknown'}</td>
                          <td className="py-2 pr-4 capitalize">{dispute.category.replace('_', ' ')}</td>
                          <td className="py-2 pr-4 max-w-[200px] truncate">{dispute.subject}</td>
                          <td className="py-2 pr-4">
                            <span className={`px-2 py-1 rounded text-xs ${
                              dispute.priority === 3 ? 'bg-red-500/20 text-red-400' :
                              dispute.priority === 2 ? 'bg-yellow-500/20 text-yellow-400' :
                              'bg-gray-500/20 text-gray-400'
                            }`}>
                              {dispute.priority === 3 ? 'High' : dispute.priority === 2 ? 'Medium' : 'Low'}
                            </span>
                          </td>
                          <td className="py-2 pr-4">
                            <span className={`px-2 py-1 rounded text-xs ${
                              dispute.status === 'resolved' ? 'bg-green-500/20 text-green-400' :
                              dispute.status === 'open' ? 'bg-yellow-500/20 text-yellow-400' :
                              dispute.status === 'escalated' ? 'bg-red-500/20 text-red-400' :
                              'bg-blue-500/20 text-blue-400'
                            }`}>
                              {dispute.status.replace('_', ' ')}
                            </span>
                          </td>
                          <td className="py-2">
                            <button
                              onClick={() => setSelectedDispute(dispute)}
                              className="text-wow-gold hover:underline text-sm"
                            >
                              View
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <p className="text-gray-500 text-sm">No disputes found.</p>
              )}
              {disputesLoading && <div className="text-center text-gray-400 py-4">Loading disputes...</div>}
            </div>

            {/* Booster Shifts */}
            <div className="card p-6">
              <h3 className="text-lg font-bold mb-4">Booster Shifts</h3>
              {shiftsData?.data?.shifts && shiftsData.data.shifts.length > 0 ? (
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="text-left text-gray-400 border-b border-gray-700">
                        <th className="pb-2 pr-4">Booster</th>
                        <th className="pb-2 pr-4">Start</th>
                        <th className="pb-2 pr-4">End</th>
                        <th className="pb-2 pr-4">Specialties</th>
                        <th className="pb-2 pr-4">Orders</th>
                        <th className="pb-2">Status</th>
                      </tr>
                    </thead>
                    <tbody>
                      {shiftsData.data.shifts.map((shift: BoosterShift) => (
                        <tr key={shift.id} className="border-b border-gray-700/50">
                          <td className="py-2 pr-4 font-medium">{shift.booster_name || 'Unknown'}</td>
                          <td className="py-2 pr-4">{new Date(shift.start_time).toLocaleString()}</td>
                          <td className="py-2 pr-4">{new Date(shift.end_time).toLocaleString()}</td>
                          <td className="py-2 pr-4">
                            {shift.specialties.length > 0 ? shift.specialties.join(', ') : 'Any'}
                          </td>
                          <td className="py-2 pr-4">{shift.orders_taken}/{shift.max_orders}</td>
                          <td className="py-2">
                            <span className={`px-2 py-1 rounded text-xs ${
                              shift.status === 'available' ? 'bg-green-500/20 text-green-400' :
                              shift.status === 'booked' ? 'bg-blue-500/20 text-blue-400' :
                              shift.status === 'completed' ? 'bg-gray-500/20 text-gray-400' :
                              'bg-red-500/20 text-red-400'
                            }`}>
                              {shift.status}
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <p className="text-gray-500 text-sm">No shifts scheduled. Boosters can create shifts from their dashboard.</p>
              )}
              {shiftsLoading && <div className="text-center text-gray-400 py-4">Loading shifts...</div>}
            </div>
          </div>
        )}

        {/* Create SLA Config Modal */}
        {isCreatingSLA && (
          <div className="fixed inset-0 bg-black/70 flex items-center justify-center z-50 p-4">
            <div className="card p-6 max-w-md w-full">
              <h2 className="text-xl font-bold mb-4">Create SLA Rule</h2>
              <form onSubmit={(e) => {
                e.preventDefault()
                const formData = new FormData(e.currentTarget)
                createSLAConfigMutation.mutate({
                  category: formData.get('category') as string || undefined,
                  max_assignment_time: parseInt(formData.get('max_assignment_time') as string) || 60,
                  max_start_time: parseInt(formData.get('max_start_time') as string) || 120,
                  max_completion_time: parseInt(formData.get('max_completion_time') as string) || undefined,
                })
              }}>
                <div className="space-y-4">
                  <div>
                    <label className="block text-sm text-gray-400 mb-1">Category (leave empty for global)</label>
                    <select name="category" className="select w-full">
                      <option value="">Global (All Services)</option>
                      {categoryOptions.map(cat => (
                        <option key={cat.value} value={cat.value}>{cat.label}</option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="block text-sm text-gray-400 mb-1">Max Assignment Time (minutes)</label>
                    <input type="number" name="max_assignment_time" defaultValue={60} min={5} className="input w-full" />
                  </div>
                  <div>
                    <label className="block text-sm text-gray-400 mb-1">Max Start Time (minutes)</label>
                    <input type="number" name="max_start_time" defaultValue={120} min={5} className="input w-full" />
                  </div>
                  <div>
                    <label className="block text-sm text-gray-400 mb-1">Max Completion Time (minutes, optional)</label>
                    <input type="number" name="max_completion_time" placeholder="Leave empty for no limit" min={30} className="input w-full" />
                  </div>
                </div>
                <div className="flex justify-end gap-3 mt-6">
                  <button type="button" onClick={() => setIsCreatingSLA(false)} className="btn-secondary">
                    Cancel
                  </button>
                  <button type="submit" className="btn-primary" disabled={createSLAConfigMutation.isPending}>
                    {createSLAConfigMutation.isPending ? 'Creating...' : 'Create Rule'}
                  </button>
                </div>
              </form>
            </div>
          </div>
        )}

        {/* Edit SLA Config Modal */}
        {editingSLAConfig && (
          <div className="fixed inset-0 bg-black/70 flex items-center justify-center z-50 p-4">
            <div className="card p-6 max-w-md w-full">
              <h2 className="text-xl font-bold mb-4">Edit SLA Rule</h2>
              <p className="text-sm text-gray-400 mb-4">
                {editingSLAConfig.is_global ? 'Global Default' : editingSLAConfig.category ? `Category: ${editingSLAConfig.category}` : `Service: ${editingSLAConfig.service_id?.slice(0, 8)}...`}
              </p>
              <form onSubmit={(e) => {
                e.preventDefault()
                const formData = new FormData(e.currentTarget)
                updateSLAConfigMutation.mutate({
                  configId: editingSLAConfig.id,
                  data: {
                    max_assignment_time: parseInt(formData.get('max_assignment_time') as string),
                    max_start_time: parseInt(formData.get('max_start_time') as string),
                    max_completion_time: parseInt(formData.get('max_completion_time') as string) || undefined,
                    warning_threshold: parseInt(formData.get('warning_threshold') as string),
                    critical_threshold: parseInt(formData.get('critical_threshold') as string),
                  },
                })
              }}>
                <div className="space-y-4">
                  <div>
                    <label className="block text-sm text-gray-400 mb-1">Max Assignment Time (minutes)</label>
                    <input type="number" name="max_assignment_time" defaultValue={editingSLAConfig.max_assignment_time} min={5} className="input w-full" required />
                  </div>
                  <div>
                    <label className="block text-sm text-gray-400 mb-1">Max Start Time (minutes)</label>
                    <input type="number" name="max_start_time" defaultValue={editingSLAConfig.max_start_time} min={5} className="input w-full" required />
                  </div>
                  <div>
                    <label className="block text-sm text-gray-400 mb-1">Max Completion Time (minutes, optional)</label>
                    <input type="number" name="max_completion_time" defaultValue={editingSLAConfig.max_completion_time || ''} placeholder="Leave empty for no limit" min={30} className="input w-full" />
                  </div>
                  <div className="grid grid-cols-2 gap-4">
                    <div>
                      <label className="block text-sm text-gray-400 mb-1">Warning Threshold (%)</label>
                      <input type="number" name="warning_threshold" defaultValue={editingSLAConfig.warning_threshold} min={50} max={99} className="input w-full" required />
                    </div>
                    <div>
                      <label className="block text-sm text-gray-400 mb-1">Critical Threshold (%)</label>
                      <input type="number" name="critical_threshold" defaultValue={editingSLAConfig.critical_threshold} min={50} max={99} className="input w-full" required />
                    </div>
                  </div>
                </div>
                <div className="flex justify-end gap-3 mt-6">
                  <button type="button" onClick={() => setEditingSLAConfig(null)} className="btn-secondary">
                    Cancel
                  </button>
                  <button type="submit" className="btn-primary" disabled={updateSLAConfigMutation.isPending}>
                    {updateSLAConfigMutation.isPending ? 'Saving...' : 'Save Changes'}
                  </button>
                </div>
              </form>
            </div>
          </div>
        )}

        {/* Dispute Detail Modal */}
        {selectedDispute && (
          <div className="fixed inset-0 bg-black/70 flex items-center justify-center z-50 p-4">
            <div className="card p-6 max-w-2xl w-full max-h-[90vh] overflow-y-auto">
              <div className="flex justify-between items-start mb-4">
                <div>
                  <h2 className="text-xl font-bold">{selectedDispute.subject}</h2>
                  <p className="text-sm text-gray-400">Order: {selectedDispute.order_number || selectedDispute.order_id}</p>
                </div>
                <button onClick={() => setSelectedDispute(null)} className="text-gray-400 hover:text-white">
                  <svg className="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
                  </svg>
                </button>
              </div>

              <div className="grid grid-cols-2 gap-4 mb-4 text-sm">
                <div>
                  <span className="text-gray-400">Customer:</span>
                  <span className="ml-2">{selectedDispute.customer_name || 'Unknown'}</span>
                </div>
                <div>
                  <span className="text-gray-400">Booster:</span>
                  <span className="ml-2">{selectedDispute.booster_name || 'N/A'}</span>
                </div>
                <div>
                  <span className="text-gray-400">Category:</span>
                  <span className="ml-2 capitalize">{selectedDispute.category.replace('_', ' ')}</span>
                </div>
                <div>
                  <span className="text-gray-400">Priority:</span>
                  <span className={`ml-2 ${selectedDispute.priority === 3 ? 'text-red-400' : selectedDispute.priority === 2 ? 'text-yellow-400' : 'text-gray-400'}`}>
                    {selectedDispute.priority === 3 ? 'High' : selectedDispute.priority === 2 ? 'Medium' : 'Low'}
                  </span>
                </div>
                <div>
                  <span className="text-gray-400">Status:</span>
                  <span className="ml-2 capitalize">{selectedDispute.status.replace('_', ' ')}</span>
                </div>
                <div>
                  <span className="text-gray-400">Created:</span>
                  <span className="ml-2">{new Date(selectedDispute.created_at).toLocaleString()}</span>
                </div>
              </div>

              {selectedDispute.status !== 'resolved' && (
                <div className="border-t border-gray-700 pt-4 mt-4">
                  <h4 className="font-bold mb-3">Quick Actions</h4>
                  <div className="flex flex-wrap gap-2 mb-4">
                    <button
                      onClick={() => updateDisputeStatusMutation.mutate({ disputeId: selectedDispute.id, data: { status: 'under_review' } })}
                      className="px-3 py-1 bg-blue-500/20 text-blue-400 rounded text-sm hover:bg-blue-500/30"
                    >
                      Mark Under Review
                    </button>
                    <button
                      onClick={() => updateDisputeStatusMutation.mutate({ disputeId: selectedDispute.id, data: { status: 'escalated' } })}
                      className="px-3 py-1 bg-red-500/20 text-red-400 rounded text-sm hover:bg-red-500/30"
                    >
                      Escalate
                    </button>
                  </div>

                  <h4 className="font-bold mb-3">Resolve Dispute</h4>
                  <form onSubmit={(e) => {
                    e.preventDefault()
                    const formData = new FormData(e.currentTarget)
                    resolveDisputeMutation.mutate({
                      disputeId: selectedDispute.id,
                      data: {
                        resolution_type: formData.get('resolution_type') as string,
                        resolution_notes: formData.get('resolution_notes') as string,
                        refund_amount: formData.get('refund_amount') ? parseInt(formData.get('refund_amount') as string) : undefined,
                      }
                    })
                  }}>
                    <div className="space-y-3">
                      <div>
                        <label className="block text-sm text-gray-400 mb-1">Resolution Type</label>
                        <select name="resolution_type" required className="select w-full">
                          <option value="">Select resolution...</option>
                          <option value="full_refund">Full Refund</option>
                          <option value="partial_refund">Partial Refund</option>
                          <option value="redo_service">Redo Service</option>
                          <option value="booster_warning">Booster Warning</option>
                          <option value="booster_suspended">Booster Suspended</option>
                          <option value="no_action">No Action Needed</option>
                        </select>
                      </div>
                      <div>
                        <label className="block text-sm text-gray-400 mb-1">Refund Amount (if applicable)</label>
                        <input type="number" name="refund_amount" placeholder="Gold amount" min={0} className="input w-full" />
                      </div>
                      <div>
                        <label className="block text-sm text-gray-400 mb-1">Resolution Notes (min 10 characters)</label>
                        <textarea name="resolution_notes" required minLength={10} rows={3} className="input w-full" placeholder="Describe the resolution in detail..." />
                      </div>
                    </div>
                    <div className="flex justify-end gap-3 mt-4">
                      <button type="button" onClick={() => setSelectedDispute(null)} className="btn-secondary">
                        Close
                      </button>
                      <button type="submit" className="btn-primary" disabled={resolveDisputeMutation.isPending}>
                        {resolveDisputeMutation.isPending ? 'Resolving...' : 'Resolve Dispute'}
                      </button>
                    </div>
                  </form>
                </div>
              )}

              {selectedDispute.status === 'resolved' && selectedDispute.resolution_type && (
                <div className="border-t border-gray-700 pt-4 mt-4">
                  <h4 className="font-bold mb-2 text-green-400">Resolved</h4>
                  <p className="text-sm"><span className="text-gray-400">Type:</span> {selectedDispute.resolution_type.replace('_', ' ')}</p>
                  {selectedDispute.resolved_at && (
                    <p className="text-sm"><span className="text-gray-400">Resolved:</span> {new Date(selectedDispute.resolved_at).toLocaleString()}</p>
                  )}
                </div>
              )}
            </div>
          </div>
        )}

        {/* Assign Booster Modal */}
        {assigningOrder && (
          <div className="fixed inset-0 bg-black/70 flex items-center justify-center z-50 p-4">
            <div className="card p-6 max-w-2xl w-full max-h-[90vh] overflow-y-auto">
              <div className="flex justify-between items-start mb-4">
                <div>
                  <h2 className="text-xl font-bold">Assign Booster</h2>
                  <p className="text-sm text-gray-400">
                    Order: {assigningOrder.order_number} • {assigningOrder.character_name}-{assigningOrder.character_realm}
                  </p>
                </div>
                <button onClick={() => setAssigningOrder(null)} className="text-gray-400 hover:text-white">
                  <svg className="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
                  </svg>
                </button>
              </div>

              {/* Recommendations Info */}
              {recommendationsData?.data && (
                <div className="bg-midnight-deep rounded-lg p-3 mb-4 text-sm">
                  <p className="text-gray-400">
                    Service: <span className="text-white">{recommendationsData.data.service_name || 'Unknown'}</span>
                    {recommendationsData.data.service_category && (
                      <span className="ml-2 text-xs px-2 py-0.5 bg-gray-700 rounded">{recommendationsData.data.service_category}</span>
                    )}
                  </p>
                  <p className="text-gray-400">
                    Available boosters: <span className="text-green-400">{recommendationsData.data.total_available}</span>
                  </p>
                </div>
              )}

              {/* Recommendations List */}
              {recommendationsLoading ? (
                <div className="text-center py-8 text-gray-400">Loading recommendations...</div>
              ) : recommendationsData?.data?.recommendations.length === 0 ? (
                <div className="text-center py-8 text-gray-400">No boosters available</div>
              ) : (
                <div className="space-y-2">
                  <div className="text-sm text-gray-400 mb-3">
                    Boosters ranked by score (specialty, rating, workload, availability, response time)
                  </div>
                  {recommendationsData?.data?.recommendations.map((rec, index) => (
                    <div
                      key={rec.booster_id}
                      className={`flex items-center justify-between p-3 rounded-lg transition-colors ${
                        rec.flags.top_choice
                          ? 'bg-green-500/10 border border-green-500/30'
                          : rec.is_eligible
                          ? 'bg-wow-accent hover:bg-wow-accent/80'
                          : 'bg-gray-800/50 opacity-60'
                      }`}
                    >
                      <div className="flex items-center space-x-3">
                        <div className="text-lg font-bold text-gray-500 w-6">#{index + 1}</div>
                        {rec.booster_avatar ? (
                          <img src={rec.booster_avatar} alt="" className="w-10 h-10 rounded-full" />
                        ) : (
                          <div className="w-10 h-10 rounded-full bg-gray-700 flex items-center justify-center">
                            <span className="text-gray-400">{rec.booster_name?.[0]?.toUpperCase()}</span>
                          </div>
                        )}
                        <div>
                          <div className="flex items-center gap-2">
                            <span className="font-semibold">{rec.booster_name}</span>
                            {rec.flags.top_choice && (
                              <span className="text-xs px-2 py-0.5 bg-green-500/20 text-green-400 rounded">Top Choice</span>
                            )}
                            {rec.flags.recommended && !rec.flags.top_choice && (
                              <span className="text-xs px-2 py-0.5 bg-blue-500/20 text-blue-400 rounded">Recommended</span>
                            )}
                            {rec.has_specialty && (
                              <span className="text-xs px-2 py-0.5 bg-purple-500/20 text-purple-400 rounded">Specialty</span>
                            )}
                          </div>
                          <div className="flex items-center gap-3 text-xs text-gray-400 mt-1">
                            <span>Score: <span className="text-white">{rec.score}</span></span>
                            <span>Rating: <span className="text-yellow-400">{rec.rating ? rec.rating.toFixed(1) : 'N/A'}</span></span>
                            <span>Orders: <span className={rec.flags.capacity_warning ? 'text-orange-400' : 'text-white'}>{rec.current_orders}/{rec.max_concurrent}</span></span>
                            {rec.is_on_shift && <span className="text-green-400">On Shift</span>}
                          </div>
                          {!rec.is_eligible && (
                            <div className="text-xs text-red-400 mt-1">
                              {rec.at_capacity && 'At capacity'}
                              {rec.below_min_rating && 'Below minimum rating'}
                            </div>
                          )}
                        </div>
                      </div>
                      <button
                        onClick={() => assignBoosterMutation.mutate({ orderId: assigningOrder.id, boosterId: rec.booster_id })}
                        disabled={!rec.is_eligible || assignBoosterMutation.isPending}
                        className={`px-4 py-2 rounded text-sm font-semibold transition-colors ${
                          rec.is_eligible
                            ? 'bg-blue-600 hover:bg-blue-700 text-white'
                            : 'bg-gray-700 text-gray-500 cursor-not-allowed'
                        }`}
                      >
                        {assignBoosterMutation.isPending ? 'Assigning...' : 'Assign'}
                      </button>
                    </div>
                  ))}
                </div>
              )}

              <div className="flex justify-end mt-6">
                <button onClick={() => setAssigningOrder(null)} className="btn-secondary">
                  Cancel
                </button>
              </div>
            </div>
          </div>
        )}

        {/* Audit Log Tab */}
        {activeTab === 'audit' && <AuditLogTab />}

        {/* Webhooks Tab */}
        {activeTab === 'webhooks' && <WebhooksTab />}

        {/* Bulk Import Tab */}
        {activeTab === 'import' && <BulkImportTab />}

        {/* Stats Tab */}
        {activeTab === 'stats' && (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4 sm:gap-6">
            <div className="card p-4 sm:p-6">
              <h2 className="text-lg sm:text-xl font-bold mb-4">Orders by Status</h2>
              {Object.entries(stats.orders_by_status || {}).map(([status, count]) => (
                <div key={status} className="flex items-center justify-between py-2 border-b border-gray-700 last:border-0">
                  <span className={statusConfig[status as keyof typeof statusConfig]?.color}>
                    {statusConfig[status as keyof typeof statusConfig]?.label || status}
                  </span>
                  <span className="font-bold">{count as number}</span>
                </div>
              ))}
            </div>
            <div className="card p-4 sm:p-6">
              <h2 className="text-lg sm:text-xl font-bold mb-4">Revenue</h2>
              <div className="text-2xl sm:text-4xl font-bold text-wow-gold mb-2">
                {formatGold(stats.total_gold_earned)}g
              </div>
              <p className="text-sm sm:text-base text-gray-400">Total gold from completed orders</p>
            </div>
          </div>
        )}

        {/* Payment Modal */}
        {selectedOrder && (
          <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
            <div className="bg-wow-card rounded-lg p-6 max-w-md w-full">
              <h2 className="text-xl font-bold mb-4">Confirm Payment</h2>
              <p className="text-gray-400 mb-4">
                Order: <span className="text-white">{selectedOrder.order_number}</span>
              </p>
              <p className="text-gray-400 mb-4">
                Current Total: <span className="text-wow-gold">{formatGold(selectedOrder.total_gold)}g</span> |
                Paid: <span className="text-green-400">{formatGold(selectedOrder.gold_paid)}g</span> |
                Remaining: <span className="text-yellow-400">{formatGold(selectedOrder.total_gold - selectedOrder.gold_paid)}g</span>
              </p>
              <form
                onSubmit={(e) => {
                  e.preventDefault()
                  const form = e.target as HTMLFormElement
                  const formData = new FormData(form)
                  const totalGoldValue = formData.get('total_gold') as string
                  const data: { order_id: string; gold_amount: number; character_received: string; realm_received: string; total_gold?: number } = {
                    order_id: selectedOrder.id,
                    gold_amount: parseInt(formData.get('amount') as string),
                    character_received: formData.get('character') as string,
                    realm_received: formData.get('realm') as string,
                  }
                  // Only include total_gold if it differs from current value
                  if (totalGoldValue && parseInt(totalGoldValue) !== selectedOrder.total_gold) {
                    data.total_gold = parseInt(totalGoldValue)
                  }
                  recordPaymentMutation.mutate(data)
                }}
                className="space-y-4"
              >
                <div>
                  <label className="block text-sm mb-1">Total Gold for Order (negotiated price)</label>
                  <input
                    type="number"
                    name="total_gold"
                    defaultValue={selectedOrder.total_gold}
                    className="input"
                    placeholder="Leave as-is or enter new total"
                  />
                  <p className="text-xs text-gray-500 mt-1">Change this if the final price differs from the original (affects booster 65% cut)</p>
                </div>
                <div>
                  <label className="block text-sm mb-1">Gold Amount Received Now</label>
                  <input
                    type="number"
                    name="amount"
                    defaultValue={selectedOrder.total_gold - selectedOrder.gold_paid}
                    className="input"
                    required
                  />
                </div>
                <div>
                  <label className="block text-sm mb-1">Character Received</label>
                  <input type="text" name="character" className="input" required placeholder="CharacterName" />
                </div>
                <div>
                  <label className="block text-sm mb-1">Realm</label>
                  <input type="text" name="realm" className="input" required placeholder="Realm" />
                </div>
                <div className="flex space-x-3">
                  <button type="button" onClick={() => setSelectedOrder(null)} className="btn-secondary flex-1">
                    Cancel
                  </button>
                  <button type="submit" className="btn-primary flex-1">
                    Confirm
                  </button>
                </div>
              </form>
            </div>
          </div>
        )}

        {/* Create Service Modal */}
        {isCreatingService && (
          <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
            <div className="bg-wow-card rounded-lg p-6 max-w-lg w-full max-h-[90vh] overflow-y-auto">
              <h2 className="text-xl font-bold mb-4">Create New Service</h2>
              <form
                onSubmit={(e) => {
                  e.preventDefault()
                  const form = e.target as HTMLFormElement
                  const formData = new FormData(form)
                  createServiceMutation.mutate({
                    name: formData.get('name') as string,
                    category: formData.get('category') as string,
                    description: formData.get('description') as string,
                    price_eu: parseInt(formData.get('price_eu') as string) || 0,
                    price_us: parseInt(formData.get('price_us') as string) || 0,
                    price_kr: parseInt(formData.get('price_kr') as string) || 0,
                    price_tw: parseInt(formData.get('price_tw') as string) || 0,
                    is_active: (formData.get('is_active') as string) === 'true',
                    sort_order: parseInt(formData.get('sort_order') as string) || 0,
                  })
                }}
                className="space-y-4"
              >
                <div>
                  <label className="block text-sm mb-1">Name</label>
                  <input type="text" name="name" className="input" required />
                </div>
                <div>
                  <label className="block text-sm mb-1">Category</label>
                  <select name="category" className="select" required>
                    {categoryOptions.map(opt => (
                      <option key={opt.value} value={opt.value}>{opt.label}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-sm mb-1">Description</label>
                  <textarea name="description" className="input" rows={3} required />
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-sm mb-1">Price EU (gold)</label>
                    <input type="number" name="price_eu" className="input" defaultValue="0" />
                  </div>
                  <div>
                    <label className="block text-sm mb-1">Price US (gold)</label>
                    <input type="number" name="price_us" className="input" defaultValue="0" />
                  </div>
                  <div>
                    <label className="block text-sm mb-1">Price KR (gold)</label>
                    <input type="number" name="price_kr" className="input" defaultValue="0" />
                  </div>
                  <div>
                    <label className="block text-sm mb-1">Price TW (gold)</label>
                    <input type="number" name="price_tw" className="input" defaultValue="0" />
                  </div>
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-sm mb-1">Status</label>
                    <select name="is_active" className="select">
                      <option value="true">Active</option>
                      <option value="false">Inactive</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-sm mb-1">Sort Order</label>
                    <input type="number" name="sort_order" className="input" defaultValue="0" />
                  </div>
                </div>
                <div className="flex space-x-3 pt-2">
                  <button type="button" onClick={() => setIsCreatingService(false)} className="btn-secondary flex-1">
                    Cancel
                  </button>
                  <button type="submit" className="btn-primary flex-1">
                    Create
                  </button>
                </div>
              </form>
            </div>
          </div>
        )}

        {/* Edit Service Modal */}
        {editingService && (
          <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
            <div className="bg-wow-card rounded-lg p-6 max-w-lg w-full max-h-[90vh] overflow-y-auto">
              <h2 className="text-xl font-bold mb-4">Edit Service</h2>
              <form
                onSubmit={(e) => {
                  e.preventDefault()
                  const form = e.target as HTMLFormElement
                  const formData = new FormData(form)
                  updateServiceMutation.mutate({
                    id: editingService.id,
                    data: {
                      name: formData.get('name') as string,
                      category: formData.get('category') as string,
                      description: formData.get('description') as string,
                      price_eu: parseInt(formData.get('price_eu') as string) || 0,
                      price_us: parseInt(formData.get('price_us') as string) || 0,
                      price_kr: parseInt(formData.get('price_kr') as string) || 0,
                      price_tw: parseInt(formData.get('price_tw') as string) || 0,
                      is_active: (formData.get('is_active') as string) === 'true',
                      sort_order: parseInt(formData.get('sort_order') as string) || 0,
                    }
                  })
                }}
                className="space-y-4"
              >
                <div>
                  <label className="block text-sm mb-1">Name</label>
                  <input type="text" name="name" className="input" defaultValue={editingService.name} required />
                </div>
                <div>
                  <label className="block text-sm mb-1">Category</label>
                  <select name="category" className="select" defaultValue={editingService.category} required>
                    {categoryOptions.map(opt => (
                      <option key={opt.value} value={opt.value}>{opt.label}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-sm mb-1">Description</label>
                  <textarea name="description" className="input" rows={3} defaultValue={editingService.description} required />
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-sm mb-1">Price EU (gold)</label>
                    <input type="number" name="price_eu" className="input" defaultValue={editingService.price_eu} />
                  </div>
                  <div>
                    <label className="block text-sm mb-1">Price US (gold)</label>
                    <input type="number" name="price_us" className="input" defaultValue={editingService.price_us} />
                  </div>
                  <div>
                    <label className="block text-sm mb-1">Price KR (gold)</label>
                    <input type="number" name="price_kr" className="input" defaultValue={editingService.price_kr} />
                  </div>
                  <div>
                    <label className="block text-sm mb-1">Price TW (gold)</label>
                    <input type="number" name="price_tw" className="input" defaultValue={editingService.price_tw} />
                  </div>
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-sm mb-1">Status</label>
                    <select name="is_active" className="select" defaultValue={editingService.is_active ? 'true' : 'false'}>
                      <option value="true">Active</option>
                      <option value="false">Inactive</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-sm mb-1">Sort Order</label>
                    <input type="number" name="sort_order" className="input" defaultValue={editingService.sort_order} />
                  </div>
                </div>
                <div className="flex space-x-3 pt-2">
                  <button type="button" onClick={() => setEditingService(null)} className="btn-secondary flex-1">
                    Cancel
                  </button>
                  <button type="submit" className="btn-primary flex-1">
                    Save Changes
                  </button>
                </div>
              </form>
            </div>
          </div>
        )}

        {/* Create Bundle Modal */}
        {isCreatingBundle && (
          <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
            <div className="bg-wow-card rounded-lg p-6 max-w-2xl w-full max-h-[90vh] overflow-y-auto">
              <h2 className="text-xl font-bold mb-4">Create New Bundle</h2>
              <form
                onSubmit={(e) => {
                  e.preventDefault()
                  const form = e.target as HTMLFormElement
                  const formData = new FormData(form)
                  const selectedServices = (formData.getAll('service_ids') as string[]).map(id => ({
                    service_id: id,
                    quantity: 1
                  }))
                  createBundleMutation.mutate({
                    name: formData.get('name') as string,
                    description: formData.get('description') as string,
                    discount_type: formData.get('discount_type') as string,
                    discount_value: parseInt(formData.get('discount_value') as string) || 0,
                    service_items: selectedServices,
                    price_eu: parseInt(formData.get('price_eu') as string) || 0,
                    price_us: parseInt(formData.get('price_us') as string) || 0,
                    price_kr: parseInt(formData.get('price_kr') as string) || 0,
                    price_tw: parseInt(formData.get('price_tw') as string) || 0,
                    image_url: formData.get('image_url') as string || undefined,
                    max_purchases: parseInt(formData.get('max_purchases') as string) || undefined,
                  })
                }}
                className="space-y-4"
              >
                <div>
                  <label className="block text-sm mb-1">Bundle Name</label>
                  <input type="text" name="name" className="input" placeholder="e.g., Weekly M+ Pack" required />
                </div>
                <div>
                  <label className="block text-sm mb-1">Description</label>
                  <textarea name="description" className="input" rows={3} placeholder="Describe what's included in this bundle" required />
                </div>
                <div>
                  <label className="block text-sm mb-1">Image URL (optional)</label>
                  <input type="text" name="image_url" className="input" placeholder="https://example.com/image.jpg" />
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-sm mb-1">Discount Type</label>
                    <select name="discount_type" className="select" required>
                      <option value="percentage">Percentage (%)</option>
                      <option value="flat">Flat (gold)</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-sm mb-1">Discount Value</label>
                    <input type="number" name="discount_value" className="input" placeholder="e.g., 10" required />
                  </div>
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-sm mb-1">Price EU (gold)</label>
                    <input type="number" name="price_eu" className="input" defaultValue="0" required />
                  </div>
                  <div>
                    <label className="block text-sm mb-1">Price US (gold)</label>
                    <input type="number" name="price_us" className="input" defaultValue="0" required />
                  </div>
                  <div>
                    <label className="block text-sm mb-1">Price KR (gold)</label>
                    <input type="number" name="price_kr" className="input" defaultValue="0" />
                  </div>
                  <div>
                    <label className="block text-sm mb-1">Price TW (gold)</label>
                    <input type="number" name="price_tw" className="input" defaultValue="0" />
                  </div>
                </div>
                <div>
                  <label className="block text-sm mb-1">Max Purchases (optional, leave 0 for unlimited)</label>
                  <input type="number" name="max_purchases" className="input" defaultValue="0" />
                </div>
                <div>
                  <label className="block text-sm mb-1">Included Services</label>
                  <div className="bg-wow-accent rounded p-3 max-h-48 overflow-y-auto">
                    {services.length === 0 ? (
                      <p className="text-gray-400 text-sm">No services available</p>
                    ) : (
                      services.filter(s => s.is_active).map(service => (
                        <label key={service.id} className="flex items-center gap-2 py-1 cursor-pointer hover:bg-wow-card/50 px-2 rounded">
                          <input type="checkbox" name="service_ids" value={service.id} className="rounded" />
                          <span>{service.name}</span>
                          <span className="text-gray-400 text-sm">({service.price_eu.toLocaleString()}g)</span>
                        </label>
                      ))
                    )}
                  </div>
                </div>
                <div className="flex space-x-3 pt-2">
                  <button type="button" onClick={() => setIsCreatingBundle(false)} className="btn-secondary flex-1">
                    Cancel
                  </button>
                  <button type="submit" disabled={createBundleMutation.isPending} className="btn-primary flex-1">
                    {createBundleMutation.isPending ? 'Creating...' : 'Create Bundle'}
                  </button>
                </div>
              </form>
            </div>
          </div>
        )}

        {/* Edit Bundle Modal */}
        {editingBundle && (
          <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
            <div className="bg-wow-card rounded-lg p-6 max-w-2xl w-full max-h-[90vh] overflow-y-auto">
              <h2 className="text-xl font-bold mb-4">Edit Bundle</h2>
              <form
                onSubmit={(e) => {
                  e.preventDefault()
                  const form = e.target as HTMLFormElement
                  const formData = new FormData(form)
                  const selectedServices = (formData.getAll('service_ids') as string[]).map(id => ({
                    service_id: id,
                    quantity: 1
                  }))
                  updateBundleMutation.mutate({
                    id: editingBundle.id,
                    data: {
                      name: formData.get('name') as string,
                      description: formData.get('description') as string,
                      discount_type: formData.get('discount_type') as string,
                      discount_value: parseInt(formData.get('discount_value') as string) || 0,
                      service_items: selectedServices,
                      price_eu: parseInt(formData.get('price_eu') as string) || 0,
                      price_us: parseInt(formData.get('price_us') as string) || 0,
                      price_kr: parseInt(formData.get('price_kr') as string) || 0,
                      price_tw: parseInt(formData.get('price_tw') as string) || 0,
                      image_url: formData.get('image_url') as string || undefined,
                      is_active: (formData.get('is_active') as string) === 'true',
                      max_purchases: parseInt(formData.get('max_purchases') as string) || undefined,
                    }
                  })
                }}
                className="space-y-4"
              >
                <div>
                  <label className="block text-sm mb-1">Bundle Name</label>
                  <input type="text" name="name" className="input" defaultValue={editingBundle.name} required />
                </div>
                <div>
                  <label className="block text-sm mb-1">Description</label>
                  <textarea name="description" className="input" rows={3} defaultValue={editingBundle.description} required />
                </div>
                <div>
                  <label className="block text-sm mb-1">Image URL (optional)</label>
                  <input type="text" name="image_url" className="input" defaultValue={editingBundle.image_url || ''} />
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-sm mb-1">Discount Type</label>
                    <select name="discount_type" className="select" defaultValue={editingBundle.discount_type} required>
                      <option value="percentage">Percentage (%)</option>
                      <option value="flat">Flat (gold)</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-sm mb-1">Discount Value</label>
                    <input type="number" name="discount_value" className="input" defaultValue={editingBundle.discount_value} required />
                  </div>
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-sm mb-1">Price EU (gold)</label>
                    <input type="number" name="price_eu" className="input" defaultValue={editingBundle.price_eu} required />
                  </div>
                  <div>
                    <label className="block text-sm mb-1">Price US (gold)</label>
                    <input type="number" name="price_us" className="input" defaultValue={editingBundle.price_us} required />
                  </div>
                  <div>
                    <label className="block text-sm mb-1">Price KR (gold)</label>
                    <input type="number" name="price_kr" className="input" defaultValue={editingBundle.price_kr} />
                  </div>
                  <div>
                    <label className="block text-sm mb-1">Price TW (gold)</label>
                    <input type="number" name="price_tw" className="input" defaultValue={editingBundle.price_tw} />
                  </div>
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-sm mb-1">Status</label>
                    <select name="is_active" className="select" defaultValue={editingBundle.is_active ? 'true' : 'false'}>
                      <option value="true">Active</option>
                      <option value="false">Inactive</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-sm mb-1">Max Purchases (0 = unlimited)</label>
                    <input type="number" name="max_purchases" className="input" defaultValue={editingBundle.max_purchases || 0} />
                  </div>
                </div>
                <div>
                  <label className="block text-sm mb-1">Included Services</label>
                  <div className="bg-wow-accent rounded p-3 max-h-48 overflow-y-auto">
                    {services.length === 0 ? (
                      <p className="text-gray-400 text-sm">No services available</p>
                    ) : (
                      services.filter(s => s.is_active).map(service => (
                        <label key={service.id} className="flex items-center gap-2 py-1 cursor-pointer hover:bg-wow-card/50 px-2 rounded">
                          <input
                            type="checkbox"
                            name="service_ids"
                            value={service.id}
                            defaultChecked={editingBundle.items?.some((item: any) => item.service_id === service.id)}
                            className="rounded"
                          />
                          <span>{service.name}</span>
                          <span className="text-gray-400 text-sm">({service.price_eu.toLocaleString()}g)</span>
                        </label>
                      ))
                    )}
                  </div>
                </div>
                <div className="flex space-x-3 pt-2">
                  <button type="button" onClick={() => setEditingBundle(null)} className="btn-secondary flex-1">
                    Cancel
                  </button>
                  <button type="submit" disabled={updateBundleMutation.isPending} className="btn-primary flex-1">
                    {updateBundleMutation.isPending ? 'Saving...' : 'Save Changes'}
                  </button>
                </div>
              </form>
            </div>
          </div>
        )}

        {/* Payment Code Modal */}
        {initiatingPayment && (
          <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
            <div className="bg-wow-card rounded-lg p-6 max-w-md w-full">
              <h2 className="text-xl font-bold mb-4">Pay Booster</h2>

              {!generatedPaymentCode ? (
                // Step 1: Initiate Payment
                <form
                  onSubmit={(e) => {
                    e.preventDefault()
                    const formData = new FormData(e.target as HTMLFormElement)
                    initiatePaymentMutation.mutate({
                      booster_id: initiatingPayment.booster_id,
                      amount: parseInt(formData.get('amount') as string),
                      notes: formData.get('notes') as string || undefined,
                      order_ids: initiatingPayment.unpaid_order_ids || [],
                    })
                  }}
                >
                  <div className="mb-4 space-y-2">
                    <p className="text-gray-400">
                      Booster: <span className="text-blue-400 font-bold">{initiatingPayment.booster_name}</span>
                    </p>
                    <p className="text-gray-400">
                      Unpaid Balance: <span className="text-red-400 font-bold">{initiatingPayment.total_unpaid?.toLocaleString()}g</span>
                    </p>
                  </div>

                  <div className="mb-4">
                    <label className="block text-sm text-gray-400 mb-1">Amount to Pay</label>
                    <input
                      type="number"
                      name="amount"
                      defaultValue={initiatingPayment.total_unpaid}
                      className="w-full bg-wow-accent border border-gray-600 rounded px-3 py-2"
                      required
                    />
                  </div>

                  <div className="mb-4">
                    <label className="block text-sm text-gray-400 mb-1">Notes (optional)</label>
                    <input
                      type="text"
                      name="notes"
                      placeholder="e.g., Weekly payout"
                      className="w-full bg-wow-accent border border-gray-600 rounded px-3 py-2"
                    />
                  </div>

                  <div className="flex space-x-3">
                    <button
                      type="button"
                      onClick={() => setInitiatingPayment(null)}
                      className="flex-1 bg-gray-600 hover:bg-gray-700 px-4 py-2 rounded"
                    >
                      Cancel
                    </button>
                    <button
                      type="submit"
                      disabled={initiatePaymentMutation.isPending}
                      className="flex-1 bg-green-600 hover:bg-green-700 px-4 py-2 rounded disabled:opacity-50"
                    >
                      {initiatePaymentMutation.isPending ? 'Generating...' : 'Generate Code'}
                    </button>
                  </div>
                </form>
              ) : (
                // Step 2: Show Payment Code
                <div>
                  <div className="mb-4 p-4 bg-wow-accent rounded-lg text-center">
                    <p className="text-sm text-gray-400 mb-2">Payment Code</p>
                    <div className="flex items-center justify-center space-x-2">
                      <span className="text-3xl font-mono font-bold text-wow-gold tracking-wider">
                        {generatedPaymentCode}
                      </span>
                      <button
                        onClick={() => {
                          navigator.clipboard.writeText(generatedPaymentCode)
                          setPaymentCodeCopied(true)
                          setTimeout(() => setPaymentCodeCopied(false), 2000)
                        }}
                        className="p-2 hover:bg-gray-600 rounded"
                        title="Copy to clipboard"
                      >
                        {paymentCodeCopied ? (
                          <span className="text-green-400 text-sm">Copied!</span>
                        ) : (
                          <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M8 16H6a2 2 0 01-2-2V6a2 2 0 012-2h8a2 2 0 012 2v2m-6 12h8a2 2 0 002-2v-8a2 2 0 00-2-2h-8a2 2 0 00-2 2v8a2 2 0 002 2z" />
                          </svg>
                        )}
                      </button>
                    </div>
                  </div>

                  <div className="mb-4 p-4 bg-blue-900/30 border border-blue-500/30 rounded-lg">
                    <h3 className="font-bold text-blue-400 mb-2">Instructions:</h3>
                    <ol className="text-sm text-gray-300 space-y-1 list-decimal list-inside">
                      <li>Trade the gold to the booster in-game</li>
                      <li>Share this code with them (whisper or trade note)</li>
                      <li>Booster enters the code on their dashboard or Discord</li>
                      <li>Payment is marked complete when they confirm</li>
                    </ol>
                  </div>

                  <div className="flex space-x-3">
                    <button
                      onClick={() => {
                        setInitiatingPayment(null)
                        setGeneratedPaymentCode(null)
                      }}
                      className="flex-1 bg-gray-600 hover:bg-gray-700 px-4 py-2 rounded"
                    >
                      Close
                    </button>
                    <button
                      onClick={() => {
                        // Find the payment ID from the response and mark as sent
                        const paymentId = initiatePaymentMutation.data?.data?.id
                        if (paymentId) {
                          markPaymentSentMutation.mutate(paymentId)
                        }
                      }}
                      disabled={markPaymentSentMutation.isPending}
                      className="flex-1 bg-green-600 hover:bg-green-700 px-4 py-2 rounded disabled:opacity-50"
                    >
                      {markPaymentSentMutation.isPending ? 'Saving...' : 'Payment Sent'}
                    </button>
                  </div>
                </div>
              )}
            </div>
          </div>
        )}

        {/* Booster Payout Modal (Legacy) */}
        {payoutOrder && (
          <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
            <div className="bg-wow-card rounded-lg p-6 max-w-md w-full">
              <h2 className="text-xl font-bold mb-4">Pay Booster</h2>
              <div className="mb-4 space-y-2">
                <p className="text-gray-400">
                  Order: <span className="text-white font-mono">{payoutOrder.order_number}</span>
                </p>
                <p className="text-gray-400">
                  Booster: <span className="text-blue-400">{payoutOrder.booster_name}</span>
                </p>
                <p className="text-gray-400">
                  Total Earnings: <span className="text-wow-gold">{payoutOrder.booster_earnings?.toLocaleString()}g</span>
                </p>
                <p className="text-gray-400">
                  Already Paid: <span className="text-green-400">{payoutOrder.paid_out?.toLocaleString()}g</span>
                </p>
                <p className="text-gray-400">
                  Unpaid: <span className="text-red-400 font-bold">{payoutOrder.unpaid?.toLocaleString()}g</span>
                </p>
              </div>
              <form
                onSubmit={(e) => {
                  e.preventDefault()
                  const form = e.target as HTMLFormElement
                  const formData = new FormData(form)
                  recordPayoutMutation.mutate({
                    order_id: payoutOrder.order_id,
                    gold_amount: parseInt(formData.get('amount') as string),
                    character_received: formData.get('character') as string,
                    realm_received: formData.get('realm') as string,
                    notes: `Payout to ${payoutOrder.booster_name} for order ${payoutOrder.order_number}`,
                  })
                }}
                className="space-y-4"
              >
                <div>
                  <label className="block text-sm mb-1">Gold Amount to Pay</label>
                  <input
                    type="number"
                    name="amount"
                    defaultValue={payoutOrder.unpaid}
                    className="input"
                    required
                  />
                </div>
                <div>
                  <label className="block text-sm mb-1">Booster's Character (receiving gold)</label>
                  <input type="text" name="character" className="input" required placeholder="CharacterName" />
                </div>
                <div>
                  <label className="block text-sm mb-1">Realm</label>
                  <input type="text" name="realm" className="input" required placeholder="Realm" />
                </div>
                <div className="flex space-x-3">
                  <button type="button" onClick={() => setPayoutOrder(null)} className="btn-secondary flex-1">
                    Cancel
                  </button>
                  <button
                    type="submit"
                    className="btn-primary flex-1"
                    disabled={recordPayoutMutation.isPending}
                  >
                    {recordPayoutMutation.isPending ? 'Processing...' : 'Confirm Payout'}
                  </button>
                </div>
              </form>
            </div>
          </div>
        )}

        {/* Application Review Modal */}
        {reviewingApplication && (
          <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
            <div className="bg-wow-card rounded-lg p-6 max-w-2xl w-full max-h-[90vh] overflow-y-auto">
              <h2 className="text-xl font-bold mb-4">Review Application</h2>

              {/* Application Details */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mb-6">
                <div className="space-y-3">
                  <div>
                    <span className="text-gray-400 text-sm">Discord</span>
                    <p className="font-medium">{reviewingApplication.discord_username}</p>
                    <p className="text-xs text-gray-500">{reviewingApplication.discord_id}</p>
                  </div>
                  <div>
                    <span className="text-gray-400 text-sm">Character</span>
                    <p className="font-medium">{reviewingApplication.character_name}-{reviewingApplication.character_realm}</p>
                    <p className="text-xs text-gray-500">{reviewingApplication.region}</p>
                  </div>
                  <div>
                    <span className="text-gray-400 text-sm">Hours/Week</span>
                    <p className="font-medium">{reviewingApplication.hours_per_week}h</p>
                  </div>
                  <div>
                    <span className="text-gray-400 text-sm">Payment Preference</span>
                    <p className="font-medium capitalize">{reviewingApplication.payment_preference}</p>
                  </div>
                </div>

                <div className="space-y-3">
                  <div>
                    <span className="text-gray-400 text-sm">Specialties</span>
                    <div className="flex flex-wrap gap-1 mt-1">
                      {reviewingApplication.specialties.map((s) => (
                        <span key={s} className="text-xs bg-wow-accent px-2 py-1 rounded capitalize">
                          {s.replace('_', ' ')}
                        </span>
                      ))}
                    </div>
                  </div>
                  {reviewingApplication.raiderio_url && (
                    <div>
                      <span className="text-gray-400 text-sm">Raider.io</span>
                      <p><a href={reviewingApplication.raiderio_url} target="_blank" rel="noopener noreferrer" className="text-blue-400 hover:underline break-all">{reviewingApplication.raiderio_url}</a></p>
                    </div>
                  )}
                  {reviewingApplication.warcraftlogs_url && (
                    <div>
                      <span className="text-gray-400 text-sm">Warcraftlogs</span>
                      <p><a href={reviewingApplication.warcraftlogs_url} target="_blank" rel="noopener noreferrer" className="text-blue-400 hover:underline break-all">{reviewingApplication.warcraftlogs_url}</a></p>
                    </div>
                  )}
                  <div>
                    <span className="text-gray-400 text-sm">Applied</span>
                    <p className="font-medium">{formatDate(reviewingApplication.created_at)}</p>
                  </div>
                  <div>
                    <span className="text-gray-400 text-sm">Status</span>
                    <p className={`font-medium capitalize ${
                      reviewingApplication.status === 'pending' ? 'text-yellow-400' :
                      reviewingApplication.status === 'reviewing' ? 'text-blue-400' :
                      reviewingApplication.status === 'approved' ? 'text-green-400' :
                      'text-red-400'
                    }`}>{reviewingApplication.status}</p>
                  </div>
                </div>
              </div>

              {/* Experience Description */}
              <div className="mb-6">
                <span className="text-gray-400 text-sm">Experience</span>
                <p className="mt-1 text-gray-300 bg-wow-dark p-3 rounded whitespace-pre-wrap">
                  {reviewingApplication.experience_description}
                </p>
              </div>

              {/* Admin Notes Form */}
              <form
                onSubmit={(e) => {
                  e.preventDefault()
                  const form = e.target as HTMLFormElement
                  const formData = new FormData(form)
                  const action = (e.nativeEvent as SubmitEvent).submitter?.getAttribute('data-action')
                  reviewApplicationMutation.mutate({
                    id: reviewingApplication.id,
                    data: {
                      approved: action === 'approve',
                      admin_notes: formData.get('admin_notes') as string || undefined,
                    },
                  })
                }}
                className="space-y-4"
              >
                <div>
                  <label className="block text-sm mb-1">Admin Notes (optional)</label>
                  <textarea
                    name="admin_notes"
                    className="input w-full"
                    rows={3}
                    placeholder="Notes about this application..."
                    defaultValue={reviewingApplication.admin_notes || ''}
                  />
                </div>

                <div className="flex space-x-3">
                  <button
                    type="button"
                    onClick={() => setReviewingApplication(null)}
                    className="btn-secondary flex-1"
                  >
                    Cancel
                  </button>
                  {reviewingApplication.status !== 'rejected' && (
                    <button
                      type="submit"
                      data-action="reject"
                      className="bg-red-600 hover:bg-red-700 text-white px-4 py-2 rounded flex-1"
                      disabled={reviewApplicationMutation.isPending}
                    >
                      Reject
                    </button>
                  )}
                  {reviewingApplication.status !== 'approved' && (
                    <button
                      type="submit"
                      data-action="approve"
                      className="bg-green-600 hover:bg-green-700 text-white px-4 py-2 rounded flex-1"
                      disabled={reviewApplicationMutation.isPending}
                    >
                      Approve
                    </button>
                  )}
                </div>
              </form>
            </div>
          </div>
        )}

        {/* Advertiser Application Review Modal */}
        {reviewingAdvertiserApplication && (
          <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
            <div className="bg-wow-card rounded-lg p-6 max-w-2xl w-full max-h-[90vh] overflow-y-auto">
              <h2 className="text-xl font-bold mb-4">Review Advertiser Application</h2>

              {/* Application Details */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mb-6">
                <div className="space-y-3">
                  <div>
                    <span className="text-gray-400 text-sm">Discord</span>
                    <p className="font-medium">{reviewingAdvertiserApplication.discord_username}</p>
                    <p className="text-xs text-gray-500">{reviewingAdvertiserApplication.discord_id}</p>
                  </div>
                  <div>
                    <span className="text-gray-400 text-sm">Character</span>
                    <p className="font-medium">{reviewingAdvertiserApplication.character_name}-{reviewingAdvertiserApplication.character_realm}</p>
                    <p className="text-xs text-gray-500">{reviewingAdvertiserApplication.region}</p>
                  </div>
                  <div>
                    <span className="text-gray-400 text-sm">Experience Level</span>
                    <p className="font-medium capitalize">{reviewingAdvertiserApplication.experience_level.replace('_', ' ')}</p>
                  </div>
                  <div>
                    <span className="text-gray-400 text-sm">Availability</span>
                    <p className="font-medium">{reviewingAdvertiserApplication.availability} hours/week</p>
                  </div>
                </div>

                <div className="space-y-3">
                  <div>
                    <span className="text-gray-400 text-sm">Languages</span>
                    <div className="flex flex-wrap gap-1 mt-1">
                      {reviewingAdvertiserApplication.languages.map((lang) => (
                        <span key={lang} className="text-xs bg-blue-600/30 px-2 py-1 rounded">
                          {lang}
                        </span>
                      ))}
                    </div>
                  </div>
                  {reviewingAdvertiserApplication.previous_communities && (
                    <div>
                      <span className="text-gray-400 text-sm">Previous Communities</span>
                      <p className="text-sm text-gray-300">{reviewingAdvertiserApplication.previous_communities}</p>
                    </div>
                  )}
                  <div>
                    <span className="text-gray-400 text-sm">Applied</span>
                    <p className="font-medium">{formatDate(reviewingAdvertiserApplication.created_at)}</p>
                  </div>
                  <div>
                    <span className="text-gray-400 text-sm">Status</span>
                    <p className={`font-medium capitalize ${
                      reviewingAdvertiserApplication.status === 'pending' ? 'text-yellow-400' :
                      reviewingAdvertiserApplication.status === 'reviewing' ? 'text-blue-400' :
                      reviewingAdvertiserApplication.status === 'approved' ? 'text-green-400' :
                      'text-red-400'
                    }`}>{reviewingAdvertiserApplication.status}</p>
                  </div>
                </div>
              </div>

              {/* Why Join */}
              <div className="mb-6">
                <span className="text-gray-400 text-sm">Why do they want to join?</span>
                <p className="mt-1 text-gray-300 bg-wow-dark p-3 rounded whitespace-pre-wrap">
                  {reviewingAdvertiserApplication.why_join}
                </p>
              </div>

              {/* Admin Notes Form */}
              <form
                onSubmit={(e) => {
                  e.preventDefault()
                  const form = e.target as HTMLFormElement
                  const formData = new FormData(form)
                  const action = (e.nativeEvent as SubmitEvent).submitter?.getAttribute('data-action')
                  reviewAdvertiserApplicationMutation.mutate({
                    id: reviewingAdvertiserApplication.id,
                    data: {
                      approved: action === 'approve',
                      admin_notes: formData.get('admin_notes') as string || undefined,
                    },
                  })
                }}
                className="space-y-4"
              >
                <div>
                  <label className="block text-sm mb-1">Admin Notes (optional)</label>
                  <textarea
                    name="admin_notes"
                    className="input w-full"
                    rows={3}
                    placeholder="Notes about this application..."
                    defaultValue={reviewingAdvertiserApplication.admin_notes || ''}
                  />
                </div>

                <div className="flex space-x-3">
                  <button
                    type="button"
                    onClick={() => setReviewingAdvertiserApplication(null)}
                    className="btn-secondary flex-1"
                  >
                    Cancel
                  </button>
                  {reviewingAdvertiserApplication.status !== 'rejected' && (
                    <button
                      type="submit"
                      data-action="reject"
                      className="bg-red-600 hover:bg-red-700 text-white px-4 py-2 rounded flex-1"
                      disabled={reviewAdvertiserApplicationMutation.isPending}
                    >
                      Reject
                    </button>
                  )}
                  {reviewingAdvertiserApplication.status !== 'approved' && (
                    <button
                      type="submit"
                      data-action="approve"
                      className="bg-green-600 hover:bg-green-700 text-white px-4 py-2 rounded flex-1"
                      disabled={reviewAdvertiserApplicationMutation.isPending}
                    >
                      Approve
                    </button>
                  )}
                </div>
              </form>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}

// Audit Log Tab Component
function AuditLogTab() {
  const [actionFilter, setActionFilter] = useState('')
  const [resourceTypeFilter, setResourceTypeFilter] = useState('')
  const [page, setPage] = useState(0)
  const limit = 25

  const { data: auditData, isLoading } = useQuery({
    queryKey: ['audit-logs', actionFilter, resourceTypeFilter, page],
    queryFn: () => adminApi.getAuditLogs({
      action: actionFilter || undefined,
      resource_type: resourceTypeFilter || undefined,
      limit,
      offset: page * limit
    }),
  })

  const { data: actionsData } = useQuery({
    queryKey: ['audit-actions'],
    queryFn: () => adminApi.getAuditActions(),
  })

  const { data: resourceTypesData } = useQuery({
    queryKey: ['audit-resource-types'],
    queryFn: () => adminApi.getResourceTypes(),
  })

  const logs = auditData?.data?.logs || []
  const total = auditData?.data?.total || 0
  const actions = actionsData?.data?.actions || []
  const resourceTypes = resourceTypesData?.data?.resource_types || []

  const formatDate = (dateStr: string) => {
    return new Date(dateStr).toLocaleString()
  }

  const getActionColor = (action: string) => {
    if (action.includes('created') || action.includes('approved')) return 'text-green-400'
    if (action.includes('deleted') || action.includes('cancelled') || action.includes('rejected')) return 'text-red-400'
    if (action.includes('updated') || action.includes('assigned')) return 'text-blue-400'
    if (action.includes('payment') || action.includes('payout')) return 'text-wow-gold'
    return 'text-gray-300'
  }

  return (
    <div className="card p-4 sm:p-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
        <h2 className="text-lg sm:text-xl font-bold">Audit Log</h2>
        <div className="flex flex-wrap gap-2">
          <select
            value={actionFilter}
            onChange={(e) => { setActionFilter(e.target.value); setPage(0) }}
            className="select text-sm"
          >
            <option value="">All Actions</option>
            {actions.map((a: any) => (
              <option key={a.value} value={a.value}>{a.label}</option>
            ))}
          </select>
          <select
            value={resourceTypeFilter}
            onChange={(e) => { setResourceTypeFilter(e.target.value); setPage(0) }}
            className="select text-sm"
          >
            <option value="">All Resources</option>
            {resourceTypes.map((t: string) => (
              <option key={t} value={t}>{t.charAt(0).toUpperCase() + t.slice(1)}</option>
            ))}
          </select>
        </div>
      </div>

      {isLoading ? (
        <div className="text-center py-8 text-gray-400">Loading audit logs...</div>
      ) : logs.length === 0 ? (
        <div className="text-center py-8 text-gray-400">No audit logs found</div>
      ) : (
        <>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-gray-700 text-gray-400">
                  <th className="text-left py-2 px-2">Time</th>
                  <th className="text-left py-2 px-2">User</th>
                  <th className="text-left py-2 px-2">Action</th>
                  <th className="text-left py-2 px-2">Resource</th>
                  <th className="text-left py-2 px-2">Details</th>
                </tr>
              </thead>
              <tbody>
                {logs.map((log: any) => (
                  <tr key={log.id} className="border-b border-gray-800 hover:bg-wow-accent/20">
                    <td className="py-2 px-2 text-gray-400 whitespace-nowrap">{formatDate(log.created_at)}</td>
                    <td className="py-2 px-2">
                      <div className="text-white">{log.user_name || 'System'}</div>
                      {log.user_role && <div className="text-xs text-gray-500">{log.user_role}</div>}
                    </td>
                    <td className={`py-2 px-2 ${getActionColor(log.action)}`}>
                      {log.action.replace(/_/g, ' ')}
                    </td>
                    <td className="py-2 px-2">
                      {log.resource_name && <div className="text-white">{log.resource_name}</div>}
                      {log.resource_type && <div className="text-xs text-gray-500">{log.resource_type}</div>}
                    </td>
                    <td className="py-2 px-2 text-gray-400 max-w-xs truncate">
                      {Object.keys(log.details || {}).length > 0 && (
                        <span title={JSON.stringify(log.details, null, 2)}>
                          {JSON.stringify(log.details).substring(0, 50)}...
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="flex items-center justify-between mt-4">
            <div className="text-sm text-gray-400">
              Showing {page * limit + 1}-{Math.min((page + 1) * limit, total)} of {total}
            </div>
            <div className="flex gap-2">
              <button
                onClick={() => setPage(p => Math.max(0, p - 1))}
                disabled={page === 0}
                className="btn-secondary px-3 py-1 text-sm disabled:opacity-50"
              >
                Previous
              </button>
              <button
                onClick={() => setPage(p => p + 1)}
                disabled={(page + 1) * limit >= total}
                className="btn-secondary px-3 py-1 text-sm disabled:opacity-50"
              >
                Next
              </button>
            </div>
          </div>
        </>
      )}
    </div>
  )
}

// Webhooks Tab Component
function WebhooksTab() {
  const queryClient = useQueryClient()
  const [isCreating, setIsCreating] = useState(false)
  const [editingWebhook, setEditingWebhook] = useState<any>(null)
  const [viewingDeliveries, setViewingDeliveries] = useState<string | null>(null)

  const { data: webhooksData, isLoading } = useQuery({
    queryKey: ['webhooks'],
    queryFn: () => adminApi.getWebhooks(),
  })

  const { data: eventTypesData } = useQuery({
    queryKey: ['webhook-event-types'],
    queryFn: () => adminApi.getWebhookEventTypes(),
  })

  const { data: deliveriesData } = useQuery({
    queryKey: ['webhook-deliveries', viewingDeliveries],
    queryFn: () => adminApi.getWebhookDeliveries(viewingDeliveries!, { limit: 20 }),
    enabled: !!viewingDeliveries,
  })

  const createMutation = useMutation({
    mutationFn: (data: any) => adminApi.createWebhook(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['webhooks'] })
      setIsCreating(false)
    },
  })

  const updateMutation = useMutation({
    mutationFn: ({ id, data }: { id: string; data: any }) => adminApi.updateWebhook(id, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['webhooks'] })
      setEditingWebhook(null)
    },
  })

  const deleteMutation = useMutation({
    mutationFn: (id: string) => adminApi.deleteWebhook(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['webhooks'] })
    },
  })

  const testMutation = useMutation({
    mutationFn: (id: string) => adminApi.testWebhook(id),
    onSuccess: (res) => {
      alert(res.data.success ? 'Test successful!' : `Test failed: ${res.data.error_message}`)
    },
  })

  const webhooks = webhooksData?.data || []
  const eventTypes = eventTypesData?.data?.event_types || []
  const deliveries = deliveriesData?.data?.deliveries || []

  const formatDate = (dateStr: string | null) => {
    if (!dateStr) return 'Never'
    return new Date(dateStr).toLocaleString()
  }

  return (
    <div className="space-y-4">
      <div className="card p-4 sm:p-6">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
          <h2 className="text-lg sm:text-xl font-bold">Webhooks</h2>
          <button onClick={() => setIsCreating(true)} className="btn-primary">
            + Create Webhook
          </button>
        </div>

        {isLoading ? (
          <div className="text-center py-8 text-gray-400">Loading webhooks...</div>
        ) : webhooks.length === 0 ? (
          <div className="text-center py-8 text-gray-400">
            No webhooks configured. Create one to receive real-time events.
          </div>
        ) : (
          <div className="space-y-3">
            {webhooks.map((webhook: any) => (
              <div key={webhook.id} className="bg-wow-accent/20 rounded-lg p-4">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="font-bold text-white">{webhook.name}</span>
                      <span className={`text-xs px-2 py-0.5 rounded ${webhook.is_active ? 'bg-green-500/20 text-green-400' : 'bg-red-500/20 text-red-400'}`}>
                        {webhook.is_active ? 'Active' : 'Inactive'}
                      </span>
                    </div>
                    <div className="text-sm text-gray-400 truncate max-w-md">{webhook.url}</div>
                    <div className="text-xs text-gray-500 mt-1">
                      Events: {webhook.events?.length || 0} | Last triggered: {formatDate(webhook.last_triggered_at)}
                      {webhook.failure_count > 0 && (
                        <span className="text-red-400 ml-2">({webhook.failure_count} failures)</span>
                      )}
                    </div>
                  </div>
                  <div className="flex gap-2">
                    <button
                      onClick={() => setViewingDeliveries(webhook.id)}
                      className="btn-secondary text-xs px-2 py-1"
                    >
                      Logs
                    </button>
                    <button
                      onClick={() => testMutation.mutate(webhook.id)}
                      disabled={testMutation.isPending}
                      className="btn-secondary text-xs px-2 py-1"
                    >
                      Test
                    </button>
                    <button
                      onClick={() => setEditingWebhook(webhook)}
                      className="btn-secondary text-xs px-2 py-1"
                    >
                      Edit
                    </button>
                    <button
                      onClick={() => {
                        if (confirm('Delete this webhook?')) {
                          deleteMutation.mutate(webhook.id)
                        }
                      }}
                      className="bg-red-600 hover:bg-red-700 text-white text-xs px-2 py-1 rounded"
                    >
                      Delete
                    </button>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Create/Edit Webhook Modal */}
      {(isCreating || editingWebhook) && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
          <div className="bg-wow-card rounded-lg p-6 max-w-lg w-full max-h-[90vh] overflow-y-auto">
            <h2 className="text-xl font-bold mb-4">
              {editingWebhook ? 'Edit Webhook' : 'Create Webhook'}
            </h2>
            <form
              onSubmit={(e) => {
                e.preventDefault()
                const form = e.target as HTMLFormElement
                const formData = new FormData(form)
                const selectedEvents = eventTypes
                  .filter((et: any) => formData.get(`event_${et.value}`) === 'on')
                  .map((et: any) => et.value)

                const data = {
                  name: formData.get('name') as string,
                  url: formData.get('url') as string,
                  events: selectedEvents,
                  secret: formData.get('secret') as string || undefined,
                  description: formData.get('description') as string || undefined,
                  is_active: formData.get('is_active') === 'on',
                }

                if (editingWebhook) {
                  updateMutation.mutate({ id: editingWebhook.id, data })
                } else {
                  createMutation.mutate(data)
                }
              }}
              className="space-y-4"
            >
              <div>
                <label className="block text-sm mb-1">Name</label>
                <input
                  type="text"
                  name="name"
                  className="input"
                  defaultValue={editingWebhook?.name}
                  required
                />
              </div>
              <div>
                <label className="block text-sm mb-1">URL</label>
                <input
                  type="url"
                  name="url"
                  className="input"
                  defaultValue={editingWebhook?.url}
                  placeholder="https://example.com/webhook"
                  required
                />
              </div>
              <div>
                <label className="block text-sm mb-1">Secret (optional, for HMAC signature)</label>
                <input
                  type="text"
                  name="secret"
                  className="input"
                  placeholder="Leave blank to not change"
                />
              </div>
              <div>
                <label className="block text-sm mb-1">Description (optional)</label>
                <textarea
                  name="description"
                  className="input"
                  rows={2}
                  defaultValue={editingWebhook?.description}
                />
              </div>
              <div>
                <label className="block text-sm mb-2">Events to Subscribe</label>
                <div className="grid grid-cols-2 gap-2 max-h-48 overflow-y-auto">
                  {eventTypes.map((et: any) => (
                    <label key={et.value} className="flex items-center gap-2 text-sm">
                      <input
                        type="checkbox"
                        name={`event_${et.value}`}
                        defaultChecked={editingWebhook?.events?.includes(et.value)}
                      />
                      {et.label}
                    </label>
                  ))}
                </div>
              </div>
              {editingWebhook && (
                <div>
                  <label className="flex items-center gap-2 text-sm">
                    <input
                      type="checkbox"
                      name="is_active"
                      defaultChecked={editingWebhook.is_active}
                    />
                    Active
                  </label>
                </div>
              )}
              <div className="flex gap-3">
                <button
                  type="button"
                  onClick={() => { setIsCreating(false); setEditingWebhook(null) }}
                  className="btn-secondary flex-1"
                >
                  Cancel
                </button>
                <button type="submit" className="btn-primary flex-1">
                  {editingWebhook ? 'Save' : 'Create'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Deliveries Modal */}
      {viewingDeliveries && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
          <div className="bg-wow-card rounded-lg p-6 max-w-2xl w-full max-h-[90vh] overflow-y-auto">
            <div className="flex items-center justify-between mb-4">
              <h2 className="text-xl font-bold">Delivery Logs</h2>
              <button onClick={() => setViewingDeliveries(null)} className="text-gray-400 hover:text-white">✕</button>
            </div>
            {deliveries.length === 0 ? (
              <div className="text-center py-8 text-gray-400">No deliveries yet</div>
            ) : (
              <div className="space-y-2">
                {deliveries.map((d: any) => (
                  <div key={d.id} className="bg-wow-accent/20 rounded p-3 text-sm">
                    <div className="flex items-center justify-between">
                      <span className="font-medium">{d.event_type}</span>
                      <span className={`px-2 py-0.5 rounded text-xs ${
                        d.status === 'success' ? 'bg-green-500/20 text-green-400' :
                        d.status === 'failed' ? 'bg-red-500/20 text-red-400' :
                        'bg-yellow-500/20 text-yellow-400'
                      }`}>
                        {d.status} {d.response_status && `(${d.response_status})`}
                      </span>
                    </div>
                    <div className="text-gray-400 text-xs mt-1">
                      {formatDate(d.created_at)} | Attempts: {d.attempt_count}
                    </div>
                    {d.error_message && (
                      <div className="text-red-400 text-xs mt-1">{d.error_message}</div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  )
}

// Bulk Import Tab Component
function BulkImportTab() {
  const queryClient = useQueryClient()
  const fileInputRef = useRef<HTMLInputElement>(null)
  const [importResult, setImportResult] = useState<any>(null)

  const { data: templateData } = useQuery({
    queryKey: ['import-template'],
    queryFn: () => adminApi.getBulkImportTemplate(),
  })

  const importMutation = useMutation({
    mutationFn: (file: File) => adminApi.bulkImportOrders(file),
    onSuccess: (res) => {
      setImportResult(res.data)
      queryClient.invalidateQueries({ queryKey: ['admin-orders'] })
    },
    onError: (err: any) => {
      alert('Import failed: ' + (err.response?.data?.detail || err.message))
    },
  })

  const template = templateData?.data
  const columns = template?.columns || []

  const handleFileSelect = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (file) {
      importMutation.mutate(file)
    }
  }

  const downloadTemplate = () => {
    if (!template?.example) return
    const blob = new Blob([template.example], { type: 'text/csv' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = 'order_import_template.csv'
    a.click()
    URL.revokeObjectURL(url)
  }

  return (
    <div className="space-y-4">
      <div className="card p-4 sm:p-6">
        <h2 className="text-lg sm:text-xl font-bold mb-4">Bulk Order Import</h2>

        <div className="grid md:grid-cols-2 gap-6">
          {/* Upload Section */}
          <div>
            <h3 className="font-medium mb-3">Upload CSV File</h3>
            <div
              onClick={() => fileInputRef.current?.click()}
              className="border-2 border-dashed border-gray-600 rounded-lg p-8 text-center cursor-pointer hover:border-wow-gold transition-colors"
            >
              <input
                ref={fileInputRef}
                type="file"
                accept=".csv"
                onChange={handleFileSelect}
                className="hidden"
              />
              <div className="text-4xl mb-2">📁</div>
              <div className="text-gray-400">Click to select CSV file</div>
              <div className="text-xs text-gray-500 mt-1">or drag and drop</div>
            </div>

            {importMutation.isPending && (
              <div className="mt-4 text-center text-wow-gold">Importing orders...</div>
            )}

            {importResult && (
              <div className="mt-4 p-4 bg-wow-accent/20 rounded-lg">
                <h4 className="font-medium mb-2">Import Results</h4>
                <div className="text-sm space-y-1">
                  <div>Total rows: <span className="text-white">{importResult.total_rows}</span></div>
                  <div>Successful: <span className="text-green-400">{importResult.successful}</span></div>
                  <div>Failed: <span className="text-red-400">{importResult.failed}</span></div>
                </div>
                {importResult.errors?.length > 0 && (
                  <div className="mt-3">
                    <div className="text-sm text-red-400 mb-1">Errors:</div>
                    <div className="max-h-32 overflow-y-auto text-xs">
                      {importResult.errors.map((err: any, i: number) => (
                        <div key={i} className="text-red-300">Row {err.row}: {err.error}</div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Template Info */}
          <div>
            <h3 className="font-medium mb-3">CSV Format</h3>
            <div className="bg-wow-accent/20 rounded-lg p-4">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-gray-700">
                    <th className="text-left py-1">Column</th>
                    <th className="text-left py-1">Required</th>
                  </tr>
                </thead>
                <tbody>
                  {columns.map((col: any) => (
                    <tr key={col.name} className="border-b border-gray-800">
                      <td className="py-1">
                        <div className="text-white">{col.name}</div>
                        <div className="text-xs text-gray-500">{col.description}</div>
                      </td>
                      <td className="py-1">
                        <span className={col.required ? 'text-red-400' : 'text-gray-500'}>
                          {col.required ? 'Yes' : 'No'}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <button
                onClick={downloadTemplate}
                className="btn-secondary w-full mt-4 text-sm"
              >
                Download Template CSV
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}

export default AdminDashboard
