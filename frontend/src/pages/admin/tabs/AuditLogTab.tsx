import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { adminApi } from '../../../services/api'

export default function AuditLogTab() {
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
