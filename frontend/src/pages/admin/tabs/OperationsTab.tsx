import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useAuth } from '../../../context/AuthContext'
import { hasRole } from '../../../services/api/auth'
import { operationsApi, SLAConfig, SLABreach, Dispute, BoosterShift } from '../../../services/api'
import { deadline } from '../../booster/shared/RollCountdown'
import { DataTable, type Column, SlidePanel, ConfirmAction, useToast } from '../../../components/admin/shared'
import { GAME_ROLE_LABELS } from '../../../utils/wow-constants'
import DisputeEvidence from '../../../components/DisputeEvidence'
import { FailedQuery } from '../../../components/ui/QueryError'
import StatusBadge from '../../../components/ui/StatusBadge'
import { stateOf } from '../../../utils/status'
import { apiReason } from '../../../utils/apiError'
import { formatGold, utcDate } from '../../../utils/format'
import { ANOTHER_ADMIN_WRITES } from '../../../utils/permissions'

const TEAM_STATES = { leader: 'Leader', member: null, former: 'Former member' }

const categoryOptions = [
  { value: 'MYTHIC_PLUS', label: 'Mythic+' },
  { value: 'RAID', label: 'Raids' },
  { value: 'PVP', label: 'PvP' },
  { value: 'LEVELING', label: 'Leveling' },
  { value: 'ACHIEVEMENT', label: 'Achievements' },
]

export default function OperationsTab() {
  const { user, isAuthenticated } = useAuth()
  const queryClient = useQueryClient()
  const { addToast } = useToast()
  const [slaDays, setSLADays] = useState(30)
  const [disputeStatusFilter, setDisputeStatusFilter] = useState<string>('')
  const [selectedDispute, setSelectedDispute] = useState<Dispute | null>(null)
  const [slaPanel, setSlaPanel] = useState<'create' | 'edit' | null>(null)
  const [editingSLAConfig, setEditingSLAConfig] = useState<SLAConfig | null>(null)
  const [deleteSLATarget, setDeleteSLATarget] = useState<string | null>(null)
  // A warning goes to one account, even if a team did the order
  const whoIsWarned = selectedDispute?.team && selectedDispute.booster_name ? ` (${selectedDispute.booster_name})` : ''

  // Operations queries
  const slaStatsQuery = useQuery({
    queryKey: ['sla-stats', slaDays],
    queryFn: () => operationsApi.getSLAStats(slaDays),
    enabled: isAuthenticated && hasRole(user, 'admin'),
  })
  const { data: slaStatsData, isLoading: slaStatsLoading } = slaStatsQuery

  const slaConfigsQuery = useQuery({
    queryKey: ['sla-configs'],
    queryFn: () => operationsApi.getSLAConfigs(),
    enabled: isAuthenticated && hasRole(user, 'admin'),
  })
  const slaConfigsData = slaConfigsQuery.data

  const slaBreachesQuery = useQuery({
    queryKey: ['sla-breaches'],
    queryFn: () => operationsApi.getSLABreaches({ limit: 50 }),
    enabled: isAuthenticated && hasRole(user, 'admin'),
  })

  const disputesQuery = useQuery({
    queryKey: ['disputes', disputeStatusFilter],
    queryFn: () => operationsApi.getDisputes({ status: disputeStatusFilter || undefined, limit: 50 }),
    enabled: isAuthenticated && hasRole(user, 'admin'),
  })

  const { data: disputeStatsData } = useQuery({
    queryKey: ['dispute-stats'],
    queryFn: () => operationsApi.getDisputeStats(),
    enabled: isAuthenticated && hasRole(user, 'admin'),
  })

  const shiftsQuery = useQuery({
    queryKey: ['shifts'],
    queryFn: () => operationsApi.getShifts(),
    enabled: isAuthenticated && hasRole(user, 'admin'),
  })

  const autoAssignQuery = useQuery({
    queryKey: ['auto-assign-config'],
    queryFn: () => operationsApi.getAutoAssignConfig(),
    enabled: isAuthenticated && hasRole(user, 'admin'),
  })
  const autoAssignData = autoAssignQuery.data

  // Mutations
  const createSLAConfigMutation = useMutation({
    mutationFn: (data: { service_id?: string; category?: string; max_assignment_time: number; max_start_time: number; max_completion_time?: number }) =>
      operationsApi.createSLAConfig(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['sla-configs'] })
      setSlaPanel(null)
      addToast({ type: 'success', title: 'SLA rule created' })
    },
    onError: (err: any) => {
      addToast({ type: 'error', title: 'Failed to create SLA rule', message: apiReason(err, err.message) })
    },
  })

  const updateSLAConfigMutation = useMutation({
    mutationFn: ({ configId, data }: { configId: string; data: { max_assignment_time?: number; max_start_time?: number; max_completion_time?: number; warning_threshold?: number; critical_threshold?: number } }) =>
      operationsApi.updateSLAConfig(configId, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['sla-configs'] })
      setSlaPanel(null)
      setEditingSLAConfig(null)
      addToast({ type: 'success', title: 'SLA rule updated' })
    },
    onError: (err: any) => {
      addToast({ type: 'error', title: 'Failed to update SLA rule', message: apiReason(err, err.message) })
    },
  })

  const deleteSLAConfigMutation = useMutation({
    mutationFn: (configId: string) => operationsApi.deleteSLAConfig(configId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['sla-configs'] })
      setDeleteSLATarget(null)
      addToast({ type: 'success', title: 'SLA rule deleted' })
    },
    onError: (err: any) => {
      addToast({ type: 'error', title: 'Failed to delete SLA rule', message: apiReason(err, err.message) })
    },
  })

  const updateDisputeStatusMutation = useMutation({
    mutationFn: ({ disputeId, data }: { disputeId: string; data: { status: string; assigned_to?: string } }) =>
      operationsApi.updateDisputeStatus(disputeId, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['disputes'] })
      queryClient.invalidateQueries({ queryKey: ['dispute-stats'] })
      addToast({ type: 'success', title: 'Dispute status updated' })
    },
    onError: (err: any) => {
      addToast({ type: 'error', title: 'Failed to update dispute', message: apiReason(err, err.message) })
    },
  })

  const resolveDisputeMutation = useMutation({
    mutationFn: ({ disputeId, data }: { disputeId: string; data: { resolution_type: string; resolution_notes: string; refund_amount?: number } }) =>
      operationsApi.resolveDispute(disputeId, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['disputes'] })
      queryClient.invalidateQueries({ queryKey: ['dispute-stats'] })
      setSelectedDispute(null)
      addToast({ type: 'success', title: 'Dispute resolved' })
    },
    onError: (err: any) => {
      addToast({ type: 'error', title: 'Failed to resolve dispute', message: apiReason(err, err.message) })
    },
  })

  // DataTable column definitions
  const breachColumns: Column<SLABreach>[] = [
    {
      key: 'order_number',
      header: 'Order',
      sortable: true,
      render: (breach) => (
        <span className="font-medium">{breach.order_number || breach.order_id.slice(0, 8)}</span>
      ),
    },
    {
      key: 'breach_type',
      header: 'Type',
      sortable: true,
      render: (breach) => <span className="capitalize">{breach.breach_type}</span>,
    },
    {
      key: 'status',
      header: 'Status',
      sortable: true,
      render: (breach) => (
        <StatusBadge kind="sla" status={breach.status} />
      ),
    },
    {
      key: 'expected_by',
      header: 'Expected By',
      sortable: true,
      render: (breach) => (
        <span className="text-gray-400">{utcDate(breach.expected_by).toLocaleString('en-US')}</span>
      ),
    },
    {
      key: 'time_over_minutes',
      header: 'Over By',
      sortable: true,
      render: (breach) => (
        <span className="text-red-400">
          {breach.time_over_minutes ? `+${breach.time_over_minutes}min` : '-'}
        </span>
      ),
    },
  ]

  const disputeColumns: Column<Dispute>[] = [
    {
      key: 'order_number',
      header: 'Order',
      sortable: true,
      render: (dispute) => <span className="font-medium">{dispute.order_number || '-'}</span>,
    },
    {
      key: 'customer_name',
      header: 'Customer',
      sortable: true,
      render: (dispute) => <span>{dispute.customer_name || 'Unknown'}</span>,
    },
    {
      key: 'category',
      header: 'Category',
      sortable: true,
      render: (dispute) => <span className="capitalize">{dispute.category.replace('_', ' ')}</span>,
    },
    {
      key: 'subject',
      header: 'Subject',
      render: (dispute) => (
        <span className="max-w-[200px] truncate block">{dispute.subject}</span>
      ),
    },
    {
      key: 'priority',
      header: 'Priority',
      sortable: true,
      render: (dispute) => (
        <span className={`px-2 py-1 rounded text-xs ${
          dispute.priority === 3 ? 'bg-red-500/20 text-red-400' :
          dispute.priority === 2 ? 'bg-yellow-500/20 text-yellow-400' :
          'bg-gray-500/20 text-gray-400'
        }`}>
          {dispute.priority === 3 ? 'High' : dispute.priority === 2 ? 'Medium' : 'Low'}
        </span>
      ),
    },
    {
      key: 'status',
      header: 'Status',
      sortable: true,
      render: (dispute) => (
        <StatusBadge kind="dispute" status={dispute.status} />
      ),
    },
  ]

  const shiftColumns: Column<BoosterShift>[] = [
    {
      key: 'booster_name',
      header: 'Booster',
      sortable: true,
      render: (shift) => <span className="font-medium">{shift.booster_name || 'Unknown'}</span>,
    },
    {
      key: 'start_time',
      header: 'Start',
      sortable: true,
      render: (shift) => <span>{deadline(shift.start_time).toLocaleString('en-US')}</span>,
    },
    {
      key: 'end_time',
      header: 'End',
      sortable: true,
      render: (shift) => <span>{deadline(shift.end_time).toLocaleString('en-US')}</span>,
    },
    {
      key: 'specialties',
      header: 'Specialties',
      render: (shift) => (
        <span>{shift.specialties.length > 0 ? shift.specialties.join(', ') : 'Any'}</span>
      ),
    },
    {
      key: 'orders_taken',
      header: 'Orders',
      sortable: true,
      render: (shift) => <span>{shift.orders_taken}/{shift.max_orders}</span>,
    },
    {
      key: 'status',
      header: 'Status',
      sortable: true,
      render: (shift) => (
        <StatusBadge kind="shift" status={shift.status} />
      ),
    },
  ]

  const breaches: SLABreach[] = slaBreachesQuery.data?.data?.breaches || []
  const disputes: Dispute[] = disputesQuery.data?.data?.disputes || []
  const shifts: BoosterShift[] = shiftsQuery.data?.data?.shifts || []

  return (
    <>
      <div className="space-y-6">
        {/* SLA Overview */}
        <div className="card p-6">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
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
                onClick={() => {
                  setEditingSLAConfig(null)
                  setSlaPanel('create')
                }}
                className="btn-primary text-sm"
              >
                + Add SLA Rule
              </button>
            </div>
          </div>

          {/* SLA Stats */}
          {slaStatsLoading ? (
            <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-6">
              {[...Array(4)].map((_, i) => (
                <div key={i} className="bg-midnight-deep rounded-lg p-4 animate-pulse text-center">
                  <div className="h-7 w-16 bg-wow-accent/40 rounded mx-auto mb-2" />
                  <div className="h-3 w-20 bg-wow-accent/30 rounded mx-auto" />
                </div>
              ))}
            </div>
          ) : slaStatsQuery.isLoadingError ? (
            <div className="mb-6"><FailedQuery query={slaStatsQuery} what="the SLA figures" /></div>
          ) : slaStatsData?.data ? (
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
          ) : null}

          {/* SLA Configs */}
          <h4 className="text-sm font-bold text-gray-400 mb-3">Active SLA Rules</h4>
          {slaConfigsQuery.isLoadingError ? (
            <div className="mb-6"><FailedQuery query={slaConfigsQuery} what="the SLA rules" /></div>
          ) : slaConfigsData?.data?.configs && slaConfigsData.data.configs.length > 0 ? (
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
                      onClick={() => {
                        setEditingSLAConfig(config)
                        setSlaPanel('edit')
                      }}
                      className="p-1.5 text-gray-400 hover:text-blue-400 hover:bg-blue-500/10 rounded transition-colors"
                      title="Edit"
                    >
                      <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M11 5H6a2 2 0 00-2 2v11a2 2 0 002 2h11a2 2 0 002-2v-5m-1.414-9.414a2 2 0 112.828 2.828L11.828 15H9v-2.828l8.586-8.586z" />
                      </svg>
                    </button>
                    <button
                      onClick={() => setDeleteSLATarget(config.id)}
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
          <DataTable
            columns={breachColumns}
            data={breaches}
            isLoading={slaBreachesQuery.isLoading}
            from={{ query: slaBreachesQuery, what: 'the SLA breaches' }}
            searchPlaceholder="Search breaches..."
            searchKeys={['order_number' as keyof SLABreach]}
            emptyMessage="No SLA breaches"
            emptyDescription="No SLA breaches recorded."
          />
        </div>

        {/* Booster Recommendation Algorithm */}
        <div className="card p-6">
          <h3 className="text-lg font-bold mb-2">Booster Recommendation Algorithm</h3>
          <p className="text-sm text-gray-400 mb-4">
            When assigning orders, boosters are ranked using these weighted factors. Click &ldquo;Assign&rdquo; on any order to see recommendations.
          </p>
          {autoAssignQuery.isLoadingError && <FailedQuery query={autoAssignQuery} what="the weights of the algorithm" />}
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
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
            <h3 className="text-lg font-bold">Disputes</h3>
            <select
              value={disputeStatusFilter}
              onChange={(e) => setDisputeStatusFilter(e.target.value)}
              className="select text-sm w-full sm:w-40"
            >
              <option value="">All Statuses</option>
              {['open', 'under_review', 'awaiting_response', 'resolved', 'escalated'].map((status) => (
                <option key={status} value={status}>{stateOf('dispute', status).label}</option>
              ))}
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
          <DataTable
            columns={disputeColumns}
            data={disputes}
            isLoading={disputesQuery.isLoading}
            from={{ query: disputesQuery, what: 'the disputes' }}
            searchPlaceholder="Search disputes..."
            searchKeys={['order_number' as keyof Dispute, 'customer_name' as keyof Dispute, 'subject' as keyof Dispute]}
            onRowClick={(dispute) => setSelectedDispute(dispute)}
            emptyMessage="No disputes found"
            emptyDescription="No disputes match the current filter."
          />
        </div>

        {/* Booster Shifts */}
        <div className="card p-6">
          <h3 className="text-lg font-bold mb-4">Booster Shifts</h3>
          <DataTable
            columns={shiftColumns}
            data={shifts}
            isLoading={shiftsQuery.isLoading}
            from={{ query: shiftsQuery, what: 'the booster shifts' }}
            searchPlaceholder="Search shifts..."
            searchKeys={['booster_name' as keyof BoosterShift]}
            emptyMessage="No shifts scheduled"
            emptyDescription="Boosters can create shifts from their dashboard."
          />
        </div>
      </div>

      {/* SLA Create/Edit SlidePanel */}
      <SlidePanel
        isOpen={slaPanel === 'create'}
        onClose={() => setSlaPanel(null)}
        title="Create SLA Rule"
        width="md"
      >
        <form onSubmit={(e) => {
          e.preventDefault()
          const formData = new FormData(e.currentTarget)
          createSLAConfigMutation.mutate({
            category: formData.get('category') as string || undefined,
            max_assignment_time: parseInt(formData.get('max_assignment_time') as string) || 60,
            max_start_time: parseInt(formData.get('max_start_time') as string) || 120,
            max_completion_time: parseInt(formData.get('max_completion_time') as string) || undefined,
          })
        }} className="space-y-4">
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
          <div className="flex justify-end gap-3 pt-2">
            <button type="button" onClick={() => setSlaPanel(null)} className="btn-secondary">
              Cancel
            </button>
            <button type="submit" className="btn-primary" disabled={createSLAConfigMutation.isPending}>
              {createSLAConfigMutation.isPending ? 'Creating...' : 'Create Rule'}
            </button>
          </div>
        </form>
      </SlidePanel>

      <SlidePanel
        isOpen={slaPanel === 'edit' && !!editingSLAConfig}
        onClose={() => { setSlaPanel(null); setEditingSLAConfig(null) }}
        title="Edit SLA Rule"
        width="md"
      >
        {editingSLAConfig && (
          <>
            <p className="text-sm text-gray-400 mb-4">
              {editingSLAConfig.is_global ? 'Global Default' : editingSLAConfig.category ? `Category: ${editingSLAConfig.category}` : `Service: ${editingSLAConfig.service_id?.slice(0, 8)}...`}
            </p>
            <form onSubmit={(e) => {
              e.preventDefault()
              const formData = new FormData(e.currentTarget)
              const warning = parseInt(formData.get('warning_threshold') as string)
              const critical = parseInt(formData.get('critical_threshold') as string)
              if (warning >= critical) {
                const el = e.currentTarget.querySelector('[name="warning_threshold"]') as HTMLInputElement
                el?.setCustomValidity('Warning threshold must be less than critical threshold')
                el?.reportValidity()
                return
              }
              updateSLAConfigMutation.mutate({
                configId: editingSLAConfig.id,
                data: {
                  max_assignment_time: parseInt(formData.get('max_assignment_time') as string),
                  max_start_time: parseInt(formData.get('max_start_time') as string),
                  max_completion_time: parseInt(formData.get('max_completion_time') as string) || undefined,
                  warning_threshold: warning,
                  critical_threshold: critical,
                },
              })
            }} className="space-y-4">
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
                  <input type="number" name="warning_threshold" defaultValue={editingSLAConfig.warning_threshold} min={50} max={99} className="input w-full" required onChange={(e) => e.currentTarget.setCustomValidity('')} />
                </div>
                <div>
                  <label className="block text-sm text-gray-400 mb-1">Critical Threshold (%)</label>
                  <input type="number" name="critical_threshold" defaultValue={editingSLAConfig.critical_threshold} min={50} max={99} className="input w-full" required />
                </div>
              </div>
              <div className="flex justify-end gap-3 pt-2">
                <button type="button" onClick={() => { setSlaPanel(null); setEditingSLAConfig(null) }} className="btn-secondary">
                  Cancel
                </button>
                <button type="submit" className="btn-primary" disabled={updateSLAConfigMutation.isPending}>
                  {updateSLAConfigMutation.isPending ? 'Saving...' : 'Save Changes'}
                </button>
              </div>
            </form>
          </>
        )}
      </SlidePanel>

      {/* Dispute Detail SlidePanel */}
      <SlidePanel
        isOpen={!!selectedDispute}
        onClose={() => setSelectedDispute(null)}
        title={selectedDispute?.subject || 'Dispute Detail'}
        width="lg"
      >
        {selectedDispute && (
          <div className="space-y-4">
            <p className="text-sm text-gray-400">Order: {selectedDispute.order_number || selectedDispute.order_id}</p>

            <div className="grid grid-cols-2 gap-4 text-sm">
              <div>
                <span className="text-gray-400">Customer:</span>
                <span className="ml-2">{selectedDispute.customer_name || 'Unknown'}</span>
              </div>
              {!selectedDispute.team && (
                <div>
                  <span className="text-gray-400">Booster:</span>
                  <span className="ml-2">{selectedDispute.booster_name || 'N/A'}</span>
                </div>
              )}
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
                <span className="ml-2">{stateOf('dispute', selectedDispute.status).label}</span>
              </div>
              <div>
                <span className="text-gray-400">Created:</span>
                <span className="ml-2">{utcDate(selectedDispute.created_at).toLocaleString('en-US')}</span>
              </div>
            </div>

            {selectedDispute.team && (
              <div className="text-sm">
                <h4 id="dispute-team" className="text-gray-400 mb-1">Team</h4>
                <ul aria-labelledby="dispute-team" className="space-y-1">
                  {selectedDispute.team.map((member) => (
                    <li key={member.booster_id} className={member.state === 'former' ? 'text-gray-500' : undefined}>
                      {[
                        member.name, TEAM_STATES[member.state], member.plays && GAME_ROLE_LABELS[member.plays],
                      ].filter(Boolean).join(' · ')}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            <DisputeEvidence disputeId={selectedDispute.id} />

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
                {selectedDispute.run && (
                  <p className="mb-3 text-sm text-gray-300">
                    It is a seat of {selectedDispute.run.name}, which costs {formatGold(selectedDispute.run.price)} with its balance. A refund is given back
                    {selectedDispute.run.is_closed ? ' now: the gold opens Return gold in its order, and the platform pays it. The boosters keep their share.' : ' when an admin closes the run: it fills the line of this seat.'}
                  </p>
                )}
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
                        {!selectedDispute.is_own && <option value="full_refund">Full Refund</option>}
                        {!selectedDispute.is_own && <option value="partial_refund">Partial Refund</option>}
                        <option value="redo_service">Redo Service</option>
                        <option value="booster_warning">Booster Warning{whoIsWarned}</option>
                        <option value="booster_suspended">Booster Suspended{whoIsWarned}</option>
                        <option value="no_action">No Action Needed</option>
                      </select>
                    </div>
                    {selectedDispute.is_own ? <p className="text-sm text-gray-400">{ANOTHER_ADMIN_WRITES}</p> : (
                      <div>
                        <label className="block text-sm text-gray-400 mb-1">Refund Amount (if applicable)</label>
                        <input type="number" name="refund_amount" placeholder="Gold amount" min={0} className="input w-full" />
                      </div>
                    )}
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
                  <p className="text-sm"><span className="text-gray-400">Resolved:</span> {utcDate(selectedDispute.resolved_at).toLocaleString('en-US')}</p>
                )}
              </div>
            )}
          </div>
        )}
      </SlidePanel>

      {/* Delete SLA Confirmation */}
      <ConfirmAction
        isOpen={!!deleteSLATarget}
        onCancel={() => setDeleteSLATarget(null)}
        onConfirm={() => {
          if (deleteSLATarget) deleteSLAConfigMutation.mutate(deleteSLATarget)
        }}
        title="Delete SLA Rule"
        message="Are you sure you want to delete this SLA rule? This action cannot be undone."
        confirmLabel="Delete"
        variant="danger"
        isPending={deleteSLAConfigMutation.isPending}
      />
    </>
  )
}
