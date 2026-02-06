import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { adminApi } from '../../../services/api'
import { DataTable, type Column, SlidePanel } from '../../../components/admin/shared'
import { formatDate } from '../../../utils/admin'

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
  created_at: string
}

function getActionColor(action: string): string {
  if (action.includes('created') || action.includes('approved')) return 'text-green-400'
  if (action.includes('deleted') || action.includes('cancelled') || action.includes('rejected')) return 'text-red-400'
  if (action.includes('updated') || action.includes('assigned')) return 'text-blue-400'
  if (action.includes('payment') || action.includes('payout')) return 'text-wow-gold'
  return 'text-gray-300'
}

function getActionBg(action: string): string {
  if (action.includes('created') || action.includes('approved')) return 'bg-green-400/10'
  if (action.includes('deleted') || action.includes('cancelled') || action.includes('rejected')) return 'bg-red-400/10'
  if (action.includes('updated') || action.includes('assigned')) return 'bg-blue-400/10'
  if (action.includes('payment') || action.includes('payout')) return 'bg-wow-gold/10'
  return 'bg-gray-400/10'
}

const columns: Column<AuditLogEntry>[] = [
  {
    key: 'created_at',
    header: 'Time',
    sortable: true,
    render: (row) => (
      <span className="text-gray-400 whitespace-nowrap">{formatDate(row.created_at)}</span>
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
  const [actionFilter, setActionFilter] = useState('')
  const [resourceTypeFilter, setResourceTypeFilter] = useState('')
  const [selectedLog, setSelectedLog] = useState<AuditLogEntry | null>(null)

  const { data: auditData, isLoading } = useQuery({
    queryKey: ['audit-logs', actionFilter, resourceTypeFilter],
    queryFn: () => adminApi.getAuditLogs({
      action: actionFilter || undefined,
      resource_type: resourceTypeFilter || undefined,
      limit: 500,
      offset: 0,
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

  const logs: AuditLogEntry[] = auditData?.data?.logs ?? []
  const actions: Array<{ value: string; label: string }> = actionsData?.data?.actions ?? []
  const resourceTypes: string[] = resourceTypesData?.data?.resource_types ?? []

  return (
    <div className="space-y-4 sm:space-y-6">
      <div className="card p-4 sm:p-6">
        {/* Header with filter dropdowns */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
          <h2 className="text-lg sm:text-xl font-bold">Audit Log</h2>
          <div className="flex flex-wrap gap-2">
            <select
              value={actionFilter}
              onChange={(e) => setActionFilter(e.target.value)}
              className="select text-sm"
            >
              <option value="">All Actions</option>
              {actions.map((a) => (
                <option key={a.value} value={a.value}>{a.label}</option>
              ))}
            </select>
            <select
              value={resourceTypeFilter}
              onChange={(e) => setResourceTypeFilter(e.target.value)}
              className="select text-sm"
            >
              <option value="">All Resources</option>
              {resourceTypes.map((t) => (
                <option key={t} value={t}>{t.charAt(0).toUpperCase() + t.slice(1)}</option>
              ))}
            </select>
          </div>
        </div>

        <DataTable
          columns={columns}
          data={logs}
          isLoading={isLoading}
          searchPlaceholder="Search by user, action, or resource..."
          searchKeys={['user_name', 'action', 'resource_name', 'resource_type']}
          onRowClick={(row) => setSelectedLog(row)}
          emptyMessage="No audit logs found"
          emptyDescription="Logs will appear here as admin actions are performed"
          exportFilename="audit-logs"
        />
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
    { label: 'Time', value: formatDate(entry.created_at) },
    { label: 'User', value: entry.user_name ?? 'System' },
    { label: 'Role', value: entry.user_role },
    { label: 'Resource Type', value: entry.resource_type },
    { label: 'Resource Name', value: entry.resource_name },
    { label: 'Resource ID', value: entry.resource_id },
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
            <span className="text-white text-sm text-right">{value ?? '-'}</span>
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
