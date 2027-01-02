import PageTitle from '../../../components/PageTitle'
import { useState } from 'react'
import { Pencil, Plus, Trash2 } from 'lucide-react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Navigate, useSearchParams } from 'react-router'
import { useAuth } from '../../../context/AuthContext'
import { hasRole } from '../../../services/api/auth'
import { ROUTES } from '../../../constants/routes'
import { categoryName, categoryOptions, operationsApi, SLABreach, SLAConfig } from '../../../services/api'
import BoosterRanking from './BoosterRanking'
import { DataTable, type Column, OnlySome, SlidePanel, ConfirmAction, useToast } from '../../../components/admin/shared'
import BlockTitle from '../../../components/ui/BlockTitle'
import Field from '../../../components/ui/Field'
import { FailedQuery } from '../../../components/ui/QueryError'
import StatCard, { StatCards } from '../../../components/ui/StatCard'
import OrderLink from '../../../components/admin/OrderLink'
import StatusBadge from '../../../components/ui/StatusBadge'
import { apiReason } from '../../../utils/apiError'
import { stateOf } from '../../../utils/status'
import { formatDateTime, formatDuration, formatPercent } from '../../../utils/format'

/** The three waits of an order that can have a limit, with the names of the list. */
const KINDS = [['assignment', 'Assignment'], ['start', 'Start'], ['completion', 'Completion']] as const
const kindOf = (type: string) => KINDS.find(([kind]) => kind === type)?.[1] ?? type

/** Without the "~" of an estimate: a limit is exactly what an admin wrote. */
const exactly = (minutes: number) => formatDuration(minutes).replace('~', '')

/** A button that is only its icon, with room for a finger. */
const ICON = 'w-11 h-11 flex items-center justify-center rounded text-gray-400 hover:bg-wow-accent/50 transition-colors'

/** What a time limit is of. The one of a service goes away with it. */
const limitOf = (config: SLAConfig) => (config.is_global ? 'All Services' : config.category ? categoryName(config.category) : config.service_name!)

/** The boxes of a time limit, for a new one and for one that is there. */
function LimitTimes({ config }: { config?: SLAConfig }) {
  return (
    <>
      <Field label="Assignment (minutes)" required hint="How long an order can wait for its booster.">
        {(control) => <input {...control} type="number" name="max_assignment_time" defaultValue={config?.max_assignment_time ?? 60} min={5} className="input w-full" required />}
      </Field>
      <Field label="Start (minutes)" required hint="How long its booster can wait to start it.">
        {(control) => <input {...control} type="number" name="max_start_time" defaultValue={config?.max_start_time ?? 120} min={5} className="input w-full" required />}
      </Field>
      <Field label="Completion (minutes)" optional hint="Empty: the expected duration of the service.">
        {(control) => <input {...control} type="number" name="max_completion_time" defaultValue={config?.max_completion_time ?? ''} min={30} className="input w-full" />}
      </Field>
    </>
  )
}

export default function OperationsTab() {
  const { user, isAuthenticated } = useAuth()
  const queryClient = useQueryClient()
  const { addToast } = useToast()
  const [searchParams] = useSearchParams()
  const [slaDays, setSLADays] = useState(30)
  const [slaPanel, setSlaPanel] = useState<'create' | 'edit' | null>(null)
  const [editingSLAConfig, setEditingSLAConfig] = useState<SLAConfig | null>(null)
  const [deleteSLATarget, setDeleteSLATarget] = useState<SLAConfig | null>(null)
  // Operations queries
  const slaStatsQuery = useQuery({
    queryKey: ['sla-stats', slaDays],
    queryFn: () => operationsApi.getSLAStats(slaDays),
    enabled: isAuthenticated && hasRole(user, 'admin'),
  })
  const stats = slaStatsQuery.data?.data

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

  // Mutations
  const createSLAConfigMutation = useMutation({
    mutationFn: (data: { service_id?: string; category?: string; max_assignment_time: number; max_start_time: number; max_completion_time?: number }) =>
      operationsApi.createSLAConfig(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['sla-configs'] })
      setSlaPanel(null)
      addToast({ type: 'success', title: 'Time limit created' })
    },
    onError: (err: any) => {
      addToast({ type: 'error', title: 'Failed to create the time limit', message: apiReason(err, err.message) })
    },
  })

  const updateSLAConfigMutation = useMutation({
    mutationFn: ({ configId, data }: { configId: string; data: { max_assignment_time?: number; max_start_time?: number; max_completion_time?: number | null; warning_threshold?: number; critical_threshold?: number } }) =>
      operationsApi.updateSLAConfig(configId, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['sla-configs'] })
      setSlaPanel(null)
      setEditingSLAConfig(null)
      addToast({ type: 'success', title: 'Time limit saved' })
    },
    onError: (err: any) => {
      addToast({ type: 'error', title: 'Failed to save the time limit', message: apiReason(err, err.message) })
    },
  })

  const deleteSLAConfigMutation = useMutation({
    mutationFn: (configId: string) => operationsApi.deleteSLAConfig(configId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['sla-configs'] })
      setDeleteSLATarget(null)
      addToast({ type: 'success', title: 'Time limit deleted' })
    },
    onError: (err: any) => {
      addToast({ type: 'error', title: 'Failed to delete the time limit', message: apiReason(err, err.message) })
    },
  })

  // DataTable column definitions
  const breachColumns: Column<SLABreach>[] = [
    {
      key: 'order_number',
      header: 'Order',
      sortable: true,
      render: (breach) => (
        <OrderLink number={breach.order_number || breach.order_id.slice(0, 8)} id={breach.order_id} />
      ),
    },
    {
      key: 'breach_type',
      header: 'Type',
      sortable: true,
      render: (breach) => <span>{kindOf(breach.breach_type)}</span>,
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
        <span className="text-gray-400">{formatDateTime(breach.expected_by)}</span>
      ),
    },
    {
      key: 'time_over_minutes',
      header: 'Over By',
      sortable: true,
      render: (breach) => (
        <span className="text-red-400">
          {breach.time_over_minutes ? formatDuration(breach.time_over_minutes) : '—'}
        </span>
      ),
    },
  ]

  const breaches: SLABreach[] = slaBreachesQuery.data?.data?.breaches || []

  // The disputes were in this page: a link to one opens it where they are now
  const dispute = searchParams.get('dispute')
  if (dispute) return <Navigate to={ROUTES.adminDispute(dispute)} replace />

  return (
    <>
      <div className="space-y-6">
        <PageTitle />

        <section className="card p-4 sm:p-6">
          <div className="flex flex-wrap items-center justify-between gap-x-3">
            <BlockTitle>Late Orders</BlockTitle>
            <select value={slaDays} onChange={(e) => setSLADays(parseInt(e.target.value))} className="select text-sm w-auto mb-4" aria-label="Period">
              <option value={7}>Last 7 days</option>
              <option value={30}>Last 30 days</option>
              <option value={90}>Last 90 days</option>
            </select>
          </div>
          {slaStatsQuery.isLoadingError ? <FailedQuery query={slaStatsQuery} what="the figures of the late orders" /> : (
            <StatCards className="lg:grid-cols-3 max-lg:[&>:last-child]:col-span-2">
              <StatCard label="Orders" value={stats?.total_orders} help="The ones that were created in these days." />
              <StatCard
                label="Late Rate" value={stats?.total_orders ? formatPercent(stats.breach_rate) : undefined}
                color={!stats?.total_orders ? undefined : stats.breach_rate > 10 ? 'text-red-400' : stats.breach_rate > 5 ? 'text-yellow-400' : 'text-green-400'}
                help="The late ones for each 100 orders of these days. One that was late to start and to end counts twice."
              />
              <StatCard
                label="Late Orders" value={stats?.total_breaches} color={stats?.total_breaches ? 'text-red-400' : undefined}
                note={stats && KINDS.map(([kind, name]) => `${name} ${stats.by_type?.[kind] ?? 0}`).join(' · ')}
              />
            </StatCards>
          )}
        </section>

        <section className="card p-4 sm:p-6">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-x-3">
            <BlockTitle id="time-limits">Time Limits</BlockTitle>
            <button
              type="button"
              onClick={() => {
                setEditingSLAConfig(null)
                setSlaPanel('create')
              }}
              className="btn-primary text-sm whitespace-nowrap inline-flex items-center justify-center gap-1.5 mb-4"
            >
              <Plus size={14} />
              Create Time Limit
            </button>
          </div>
          <p className="text-sm text-gray-400 mb-3">
            Each order is watched with the expected duration of its service. A time limit changes it, and also says how long an order can wait to be assigned and to start.
          </p>
          {slaConfigsQuery.isLoading ? (
            <div className="space-y-2" aria-hidden="true">
              {[...Array(2)].map((_, i) => <div key={i} className="h-20 bg-wow-accent/50 rounded-lg animate-pulse" />)}
            </div>
          ) : slaConfigsQuery.isLoadingError ? (
            <FailedQuery query={slaConfigsQuery} what="the time limits" />
          ) : slaConfigsData?.data?.configs?.length ? (
            <ul aria-labelledby="time-limits" className="space-y-2">
              {slaConfigsData.data.configs.map((config: SLAConfig) => (
                <li key={config.id} className="bg-midnight-deep rounded-lg p-3 flex items-center justify-between gap-2">
                  <div className="min-w-0 break-words">
                    <div className="font-medium">{limitOf(config)}</div>
                    <div className="text-xs text-gray-400 mt-1">
                      {[
                        `Assignment: ${exactly(config.max_assignment_time)}`, `Start: ${exactly(config.max_start_time)}`,
                        `Completion: ${config.max_completion_time ? exactly(config.max_completion_time) : 'expected duration of the service'}`,
                      ].join(' · ')}
                    </div>
                    <div className="text-xs text-gray-400 mt-0.5">
                      {stateOf('sla', 'warning').label} from {formatPercent(config.warning_threshold)} · {stateOf('sla', 'critical').label} from {formatPercent(config.critical_threshold)}
                    </div>
                  </div>
                  <div className="flex items-center shrink-0">
                    <button
                      type="button" aria-label={`Edit ${limitOf(config)}`} className={`${ICON} hover:text-white`}
                      onClick={() => {
                        setEditingSLAConfig(config)
                        setSlaPanel('edit')
                      }}
                    >
                      <Pencil size={16} />
                    </button>
                    <button type="button" aria-label={`Delete ${limitOf(config)}`} className={`${ICON} hover:text-red-400`} onClick={() => setDeleteSLATarget(config)}>
                      <Trash2 size={16} />
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-gray-400 text-sm">No time limits yet</p>
          )}
        </section>

        {/* It does not follow the period of the figures */}
        <section className="card p-4 sm:p-6">
          <BlockTitle>The Last 50 Late Orders</BlockTitle>
          <DataTable
            columns={breachColumns}
            data={breaches}
            isLoading={slaBreachesQuery.isLoading}
            from={{ query: slaBreachesQuery, what: 'the late orders' }}
            searchPlaceholder="Order"
            searchKeys={['order_number' as keyof SLABreach]}
            emptyMessage="No late orders"
          />
          <OnlySome shown={breaches.length} total={slaBreachesQuery.data?.data?.total} />
        </section>

        <BoosterRanking />
      </div>

      <SlidePanel
        isOpen={slaPanel === 'create'}
        onClose={() => setSlaPanel(null)}
        title="Create Time Limit"
        width="md"
      >
        <form onSubmit={(e) => {
          e.preventDefault()
          const formData = new FormData(e.currentTarget)
          createSLAConfigMutation.mutate({
            category: formData.get('category') as string || undefined,
            max_assignment_time: parseInt(formData.get('max_assignment_time') as string),
            max_start_time: parseInt(formData.get('max_start_time') as string),
            max_completion_time: parseInt(formData.get('max_completion_time') as string) || undefined,
          })
        }} className="space-y-4">
          <Field label="Services" required>
            {(control) => (
              <select {...control} name="category" className="select w-full">
                <option value="">All Services</option>
                {categoryOptions().map(cat => (
                  <option key={cat.value} value={cat.value}>{cat.label}</option>
                ))}
              </select>
            )}
          </Field>
          <LimitTimes />
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={() => setSlaPanel(null)} className="btn-secondary text-sm">Cancel</button>
            <button type="submit" className="btn-primary text-sm" disabled={createSLAConfigMutation.isPending}>
              {createSLAConfigMutation.isPending ? 'Creating...' : 'Create Time Limit'}
            </button>
          </div>
        </form>
      </SlidePanel>

      <SlidePanel
        isOpen={slaPanel === 'edit' && !!editingSLAConfig}
        onClose={() => { setSlaPanel(null); setEditingSLAConfig(null) }}
        title="Edit Time Limit"
        width="md"
      >
        {editingSLAConfig && (
          <>
            <p className="text-sm text-gray-300 mb-4 break-words">{limitOf(editingSLAConfig)}</p>
            <form onSubmit={(e) => {
              e.preventDefault()
              const formData = new FormData(e.currentTarget)
              const warning = parseInt(formData.get('warning_threshold') as string)
              const critical = parseInt(formData.get('critical_threshold') as string)
              if (warning >= critical) {
                const el = e.currentTarget.querySelector('[name="warning_threshold"]') as HTMLInputElement
                el?.setCustomValidity('At Risk has to begin before Almost Late')
                el?.reportValidity()
                return
              }
              updateSLAConfigMutation.mutate({
                configId: editingSLAConfig.id,
                data: {
                  max_assignment_time: parseInt(formData.get('max_assignment_time') as string),
                  max_start_time: parseInt(formData.get('max_start_time') as string),
                  max_completion_time: parseInt(formData.get('max_completion_time') as string) || null,
                  warning_threshold: warning,
                  critical_threshold: critical,
                },
              })
            }} className="space-y-4">
              <LimitTimes config={editingSLAConfig} />
              <div className="grid grid-cols-2 gap-4">
                <Field label={`${stateOf('sla', 'warning').label} From (%)`} required>
                  {(control) => (
                    <input
                      {...control} type="number" name="warning_threshold" defaultValue={editingSLAConfig.warning_threshold} min={50} max={99} className="input w-full" required
                      onChange={(e) => e.currentTarget.setCustomValidity('')}
                    />
                  )}
                </Field>
                <Field label={`${stateOf('sla', 'critical').label} From (%)`} required>
                  {(control) => (
                    <input {...control} type="number" name="critical_threshold" defaultValue={editingSLAConfig.critical_threshold} min={50} max={99} className="input w-full" required />
                  )}
                </Field>
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button type="button" onClick={() => { setSlaPanel(null); setEditingSLAConfig(null) }} className="btn-secondary text-sm">Cancel</button>
                <button type="submit" className="btn-primary text-sm" disabled={updateSLAConfigMutation.isPending}>
                  {updateSLAConfigMutation.isPending ? 'Saving...' : 'Save Changes'}
                </button>
              </div>
            </form>
          </>
        )}
      </SlidePanel>

      <ConfirmAction
        isOpen={!!deleteSLATarget}
        onCancel={() => setDeleteSLATarget(null)}
        onConfirm={() => {
          if (deleteSLATarget) deleteSLAConfigMutation.mutate(deleteSLATarget.id)
        }}
        title="Delete Time Limit"
        message={deleteSLATarget ? `This deletes the time limit of ${limitOf(deleteSLATarget)} for good. Its orders will follow another one that covers them or, without it, the expected duration of their service.` : ''}
        confirmLabel="Delete"
        variant="danger"
        isPending={deleteSLAConfigMutation.isPending}
      />
    </>
  )
}
