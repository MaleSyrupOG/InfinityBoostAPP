import PageTitle from '../../../components/PageTitle'
import { dayBegins, dayEnds, formatDateTime } from '../../../utils/format'
import { useState } from 'react'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useAsked, useWritten } from '../../../hooks/useAsked'
import { everyPage } from '../../../utils/everyPage'
import { adminApi } from '../../../services/api'
import { DataTable, type Column, SlidePanel } from '../../../components/admin/shared'
import QueryError from '../../../components/ui/QueryError'
interface AuditLogEntry {
  id: string
  user_id: string | null
  user_name: string | null
  user_role: string | null
  action: string
  resource_type: string | null
  resource_id: string | null
  resource_name: string | null
  details: Record<string, unknown>
  ip_address: string | null
  created_at: string
}

function getActionColor(action: string): string {
  if (action.includes('created') || action.includes('approved')) return 'text-green-400'
  if (action.includes('deleted') || action.includes('cancelled') || action.includes('rejected')) return 'text-red-400'
  if (action.includes('updated') || action.includes('assigned')) return 'text-blue-400'
  if (action.includes('payment') || action.includes('payout')) return 'text-wow-gold'
  if (action.includes('sla') || action.includes('breach')) return 'text-orange-400'
  if (action.includes('dispute')) return 'text-purple-400'
  return 'text-gray-300'
}

function getActionBg(action: string): string {
  if (action.includes('created') || action.includes('approved')) return 'bg-green-400/10'
  if (action.includes('deleted') || action.includes('cancelled') || action.includes('rejected')) return 'bg-red-400/10'
  if (action.includes('updated') || action.includes('assigned')) return 'bg-blue-400/10'
  if (action.includes('payment') || action.includes('payout')) return 'bg-wow-gold/10'
  if (action.includes('sla') || action.includes('breach')) return 'bg-orange-400/10'
  if (action.includes('dispute')) return 'bg-purple-400/10'
  return 'bg-gray-400/10'
}

const columns: Column<AuditLogEntry>[] = [
  {
    key: 'created_at',
    header: 'Time',
    sortable: true,
    render: (row) => (
      <span className="text-gray-400 whitespace-nowrap">{formatDateTime(row.created_at)}</span>
    ),
    csvValue: (row) => row.created_at,
  },
  {
    key: 'user_name',
    header: 'User',
    sortable: true,
    render: (row) => (
      <div>
        <div className="text-white">{row.user_name ?? 'System'}</div>
        {row.user_role && <div className="text-xs text-gray-500">{row.user_role}</div>}
      </div>
    ),
    csvValue: (row) => `${row.user_name ?? 'System'} (${row.user_role ?? ''})`,
  },
  {
    key: 'action',
    header: 'Action',
    sortable: true,
    render: (row) => (
      <span className={`${getActionColor(row.action)} text-sm`}>
        {row.action.replace(/_/g, ' ')}
      </span>
    ),
  },
  {
    key: 'resource_name',
    header: 'Resource',
    sortable: true,
    render: (row) => (
      <div>
        {row.resource_name && <div className="text-white">{row.resource_name}</div>}
        {row.resource_type && <div className="text-xs text-gray-500">{row.resource_type}</div>}
      </div>
    ),
    csvValue: (row) => `${row.resource_name ?? ''} (${row.resource_type ?? ''})`,
  },
  {
    key: 'details',
    header: 'Details',
    render: (row) => {
      const hasDetails = Object.keys(row.details ?? {}).length > 0
      if (!hasDetails) return <span className="text-gray-500">-</span>
      const json = JSON.stringify(row.details)
      return (
        <span className="text-gray-400 text-xs" title={JSON.stringify(row.details, null, 2)}>
          {json.length > 50 ? `${json.substring(0, 50)}...` : json}
        </span>
      )
    },
    csvValue: (row) => JSON.stringify(row.details ?? {}),
  },
]

export default function AuditLogTab() {
  const [selectedLog, setSelectedLog] = useState<AuditLogEntry | null>(null)
  const { asked, filters, forApi, ask } = useAsked('action', 'resource', 'user', 'from', 'to')
  const [from, setFrom] = useWritten(filters.from, (day) => ask({ from: day }))
  const [to, setTo] = useWritten(filters.to, (day) => ask({ to: day }))

  const wanted = {
    ...forApi,
    action: filters.action || undefined,
    resource_type: filters.resource || undefined,
    user_id: filters.user || undefined,
    start_date: filters.from ? dayBegins(filters.from) : undefined,
    end_date: filters.to ? dayEnds(filters.to) : undefined,
  }
  const { data: auditData, isLoading, isLoadingError, error, refetch, isFetching, isPlaceholderData } = useQuery({
    queryKey: ['audit-logs', wanted],
    queryFn: () => adminApi.getAuditLogs(wanted),
    staleTime: 30_000,
    placeholderData: keepPreviousData,
  })

  const { data: usersData } = useQuery({
    queryKey: ['audit-users'],
    queryFn: () => adminApi.getAuditUsers(),
  })

  const { data: actionsData } = useQuery({
    queryKey: ['audit-actions'],
    queryFn: () => adminApi.getAuditActions(),
  })

  const { data: resourceTypesData } = useQuery({
    queryKey: ['audit-resource-types'],
    queryFn: () => adminApi.getResourceTypes(),
  })

  const logs: AuditLogEntry[] = auditData?.data?.logs ?? []
  const actions: Array<{ value: string; label: string }> = actionsData?.data?.actions ?? []
  const resourceTypes: string[] = resourceTypesData?.data?.resource_types ?? []

  const hasActiveFilters = Object.values(filters).some(Boolean)

  return (
    <div className="space-y-4 sm:space-y-6">
      <div className="card p-4 sm:p-6">
        {/* Header */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
          <PageTitle />
          {hasActiveFilters && (
            <button
              onClick={() => ask({ action: '', resource: '', user: '', from: '', to: '' })}
              className="text-xs text-gray-400 hover:text-white"
            >
              Clear all filters
            </button>
          )}
        </div>

        {/* Filters */}
        <div className="flex flex-wrap gap-2 mb-4">
          <select
            value={filters.action}
            onChange={(e) => ask({ action: e.target.value })}
            className="select text-sm w-full sm:w-40"
          >
            <option value="">All Actions</option>
            {actions.map((a) => (
              <option key={a.value} value={a.value}>{a.label}</option>
            ))}
          </select>

          <select
            value={filters.resource}
            onChange={(e) => ask({ resource: e.target.value })}
            className="select text-sm w-full sm:w-40"
          >
            <option value="">All Resources</option>
            {resourceTypes.map((t) => (
              <option key={t} value={t}>{t.charAt(0).toUpperCase() + t.slice(1)}</option>
            ))}
          </select>

          <select
            value={filters.user}
            onChange={(e) => ask({ user: e.target.value })}
            className="select text-sm w-full sm:w-40"
          >
            <option value="">All Users</option>
            {(usersData?.data?.users ?? []).map((u) => (
              <option key={u.id} value={u.id}>{u.name}</option>
            ))}
          </select>

          <input
            type="date"
            value={from}
            onChange={(e) => setFrom(e.target.value)}
            className="input text-sm w-full sm:w-40"
            placeholder="Start date"
            title="Start date"
          />

          <input
            type="date"
            value={to}
            onChange={(e) => setTo(e.target.value)}
            min={from || undefined}
            className="input text-sm w-full sm:w-40"
            placeholder="End date"
            title="End date"
          />
        </div>

        {isLoadingError ? (
          <QueryError error={error} onRetry={() => refetch()} what="the audit log" retrying={isFetching} />
        ) : (
          <DataTable
            columns={columns}
            data={logs}
            isLoading={isLoading}
            searchPlaceholder="Search by user, action, or resource..."
            searchKeys={['user_name', 'action', 'resource_name', 'resource_type']}
            onRowClick={(row) => setSelectedLog(row)}
            emptyMessage="No audit logs found"
            emptyDescription="Logs will appear here as admin actions are performed"
            isFiltered={hasActiveFilters}
            exportFilename="audit-logs"
            pages={{
              asked, ask, total: auditData?.data?.total ?? 0, isOld: isPlaceholderData,
              every: () => everyPage<AuditLogEntry>(200, (page) => adminApi.getAuditLogs({ ...wanted, page, page_size: 200 }).then(({ data }) => ({ rows: data.logs, total: data.total }))),
            }}
          />
        )}
      </div>

      {/* Audit Log Detail Panel */}
      <SlidePanel
        isOpen={!!selectedLog}
        onClose={() => setSelectedLog(null)}
        title="Audit Log Detail"
      >
        {selectedLog && (
          <AuditLogDetail entry={selectedLog} />
        )}
      </SlidePanel>
    </div>
  )
}

function AuditLogDetail({ entry }: { entry: AuditLogEntry }) {
  const hasDetails = Object.keys(entry.details ?? {}).length > 0

  const fields: Array<{ label: string; value: string | null }> = [
    { label: 'Time', value: formatDateTime(entry.created_at) },
    { label: 'User', value: entry.user_name ?? 'System' },
    { label: 'Role', value: entry.user_role },
    { label: 'Resource Type', value: entry.resource_type },
    { label: 'Resource Name', value: entry.resource_name },
    { label: 'Resource ID', value: entry.resource_id },
    { label: 'IP Address', value: entry.ip_address },
  ]

  return (
    <div className="space-y-4">
      {/* Action badge */}
      <div className={`inline-flex px-3 py-1.5 rounded text-sm font-medium ${getActionColor(entry.action)} ${getActionBg(entry.action)}`}>
        {entry.action.replace(/_/g, ' ')}
      </div>

      {/* Detail fields */}
      <div className="space-y-3">
        {fields.map(({ label, value }) => (
          <div key={label} className="flex justify-between items-start gap-4">
            <span className="text-gray-400 text-sm shrink-0">{label}</span>
            <span className="text-white text-sm text-right break-all">{value ?? '-'}</span>
          </div>
        ))}
      </div>

      {/* Raw JSON details */}
      {hasDetails && (
        <div>
          <h3 className="text-sm font-medium text-gray-400 mb-2">Details (JSON)</h3>
          <pre className="bg-wow-dark/50 border border-gray-700 rounded p-3 text-xs text-gray-300 overflow-x-auto whitespace-pre-wrap break-words max-h-80 overflow-y-auto">
            {JSON.stringify(entry.details, null, 2)}
          </pre>
        </div>
      )}
    </div>
  )
}
