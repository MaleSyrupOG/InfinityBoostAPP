import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useAuth } from '../../../context/AuthContext'
import { operationsApi, SLAConfig, SLABreach, Dispute, BoosterShift } from '../../../services/api'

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
  const [slaDays, setSLADays] = useState(30)
  const [disputeStatusFilter, setDisputeStatusFilter] = useState<string>('')
  const [selectedDispute, setSelectedDispute] = useState<Dispute | null>(null)
  const [isCreatingSLA, setIsCreatingSLA] = useState(false)
  const [editingSLAConfig, setEditingSLAConfig] = useState<SLAConfig | null>(null)

  // Operations queries
  const { data: slaStatsData, isLoading: slaStatsLoading } = useQuery({
    queryKey: ['sla-stats', slaDays],
    queryFn: () => operationsApi.getSLAStats(slaDays),
    enabled: isAuthenticated && user?.role === 'admin',
  })

  const { data: slaConfigsData } = useQuery({
    queryKey: ['sla-configs'],
    queryFn: () => operationsApi.getSLAConfigs(),
    enabled: isAuthenticated && user?.role === 'admin',
  })

  const { data: slaBreachesData } = useQuery({
    queryKey: ['sla-breaches'],
    queryFn: () => operationsApi.getSLABreaches({ limit: 50 }),
    enabled: isAuthenticated && user?.role === 'admin',
  })

  const { data: disputesData, isLoading: disputesLoading } = useQuery({
    queryKey: ['disputes', disputeStatusFilter],
    queryFn: () => operationsApi.getDisputes({ status: disputeStatusFilter || undefined, limit: 50 }),
    enabled: isAuthenticated && user?.role === 'admin',
  })

  const { data: disputeStatsData } = useQuery({
    queryKey: ['dispute-stats'],
    queryFn: () => operationsApi.getDisputeStats(),
    enabled: isAuthenticated && user?.role === 'admin',
  })

  const { data: shiftsData, isLoading: shiftsLoading } = useQuery({
    queryKey: ['shifts'],
    queryFn: () => operationsApi.getShifts(),
    enabled: isAuthenticated && user?.role === 'admin',
  })

  const { data: autoAssignData } = useQuery({
    queryKey: ['auto-assign-config'],
    queryFn: () => operationsApi.getAutoAssignConfig(),
    enabled: isAuthenticated && user?.role === 'admin',
  })

  // Mutations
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

  return (
    <>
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
            When assigning orders, boosters are ranked using these weighted factors. Click &ldquo;Assign&rdquo; on any order to see recommendations.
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
    </>
  )
}
