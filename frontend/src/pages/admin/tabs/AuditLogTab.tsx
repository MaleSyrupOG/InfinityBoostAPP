import { dayBegins, dayEnds, formatDateTime, formatGold } from '../../../utils/format'
import { useMemo, useState, type ReactNode } from 'react'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useAsked, useWritten } from '../../../hooks/useAsked'
import { everyPage } from '../../../utils/everyPage'
import { adminApi, type AuditLogEntry } from '../../../services/api'
import { LinkedNumbers } from '../../../components/admin/OrderLink'
import PageHead from '../../../components/admin/PageHead'
import { DataTable, type Column, DetailRow, SlidePanel } from '../../../components/admin/shared'
import { auditDetails, type Detail } from '../../../utils/auditDetails'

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

/** What the app does by itself is of it, and the details say why. */
const whoDid = ({ user_name }: AuditLogEntry) => user_name ?? 'System'
const roleOf = ({ user_role }: AuditLogEntry) => (user_role && user_role !== 'system' ? user_role.charAt(0).toUpperCase() + user_role.slice(1) : null)

/** What it was done to: "WOW-0027", and of a transaction "WOW-0030 · 50,000g". */
const whichOne = ({ resource_name }: AuditLogEntry) => resource_name?.replace(/ - (\d+)g$/, (_, gold: string) => ` · ${formatGold(Number(gold))}`)

/** A message of Discord, such as the transcript of a ticket. Any other address is only text: somebody can have written it. */
const isInDiscord = (value: string) => /^https:\/\/discord\.com\/channels\/[\d/]+$/.test(value)

const inOneLine = (details: Detail[]) => details.map(({ name, value }) => `${name}: ${value}`).join(' · ')
/** What there is room for in the list: the gold first, and neither an id nor a name that the line has already. The file and what a row opens have
 *  everything. */
function inShort(row: AuditLogEntry): string {
  const said = [row.resource_name, whoDid(row)]
  const some = auditDetails(row.details).filter(({ isId, value }) => !isId && !said.includes(value))
    .map((one) => (isInDiscord(one.value) ? { ...one, value: 'In Discord' } : one))
  return inOneLine([...some.filter(({ isGold }) => isGold), ...some.filter(({ isGold }) => !isGold)])
}

/** `orders`: the ids of the ones that the lines name, by their number. */
const columnsOf = (orders: Record<string, string>): Column<AuditLogEntry>[] => [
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
        <div className="text-white">{whoDid(row)}</div>
        {roleOf(row) && <div className="text-xs text-gray-400">{roleOf(row)}</div>}
      </div>
    ),
    csvValue: (row) => [whoDid(row), roleOf(row) && `(${roleOf(row)})`].filter(Boolean).join(' '),
  },
  {
    key: 'action',
    header: 'Action',
    sortable: true,
    render: (row) => <span className={`${getActionColor(row.action)} text-sm`}>{row.action_name}</span>,
    csvValue: (row) => row.action_name,
  },
  {
    key: 'resource_name',
    header: 'Resource',
    sortable: true,
    render: (row) => (
      <div>
        {row.resource_name && <div className="text-white break-words"><LinkedNumbers line={whichOne(row)!} ids={orders} /></div>}
        {row.resource_type_name && <div className="text-xs text-gray-400">{row.resource_type_name}</div>}
      </div>
    ),
    csvValue: (row) => [row.resource_type_name, whichOne(row)].filter(Boolean).join(': '),
  },
  {
    key: 'details',
    header: 'Details',
    render: (row) => {
      const says = inShort(row)
      // On a phone a value is at the right, and there a line that is cut loses its three points
      return says ? <span title={says} className="text-left text-gray-400 text-xs line-clamp-2 break-words">{says}</span> : <span className="text-gray-500">—</span>
    },
    csvValue: ({ details }) => inOneLine(auditDetails(details)),
  },
]

const FILTER = 'select text-sm min-w-0 sm:w-40'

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
  const logQuery = useQuery({
    queryKey: ['audit-logs', wanted],
    queryFn: () => adminApi.getAuditLogs(wanted),
    staleTime: 30_000,
    placeholderData: keepPreviousData,
  })
  const { data: auditData, isLoading, isPlaceholderData } = logQuery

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

  const logs = auditData?.data?.logs ?? []
  const orders = auditData?.data?.orders
  const columns = useMemo(() => columnsOf(orders ?? {}), [orders])
  const actions = actionsData?.data?.actions ?? []
  const resourceTypes = resourceTypesData?.data?.resource_types ?? []

  const hasActiveFilters = Object.values(filters).some(Boolean)
  const clear = () => ask({ action: '', resource: '', user: '', from: '', to: '' })

  return (
    <div className="space-y-4 sm:space-y-6">
      <PageHead>
        {/* A list with nothing has its own */}
        {hasActiveFilters && logs.length > 0 && (
          <button type="button" onClick={clear} className="btn-secondary text-sm">Clear Filters</button>
        )}
      </PageHead>

      <div className="card p-4 sm:p-6">
        <div className="grid grid-cols-2 sm:flex sm:flex-wrap sm:items-center gap-2 mb-4">
          <select value={filters.action} onChange={(e) => ask({ action: e.target.value })} aria-label="Action" className={FILTER}>
            <option value="">All Actions</option>
            {actions.map((a) => (
              <option key={a.value} value={a.value}>{a.label}</option>
            ))}
          </select>

          <select value={filters.resource} onChange={(e) => ask({ resource: e.target.value })} aria-label="Resource" className={FILTER}>
            <option value="">All Resources</option>
            {resourceTypes.map((t) => (
              <option key={t.value} value={t.value}>{t.label}</option>
            ))}
          </select>

          <select value={filters.user} onChange={(e) => ask({ user: e.target.value })} aria-label="User" className={`${FILTER} max-sm:col-span-2`}>
            <option value="">All Users</option>
            {(usersData?.data?.users ?? []).map((u) => (
              <option key={u.id} value={u.id}>{u.name}</option>
            ))}
          </select>

          {/* The two of them go together to the next line */}
          <div className="col-span-2 grid grid-cols-2 sm:flex sm:gap-3 gap-2">
            {([['From', from, setFrom, undefined], ['To', to, setTo, from || undefined]] as const).map(([name, day, setDay, min]) => (
              <label key={name} className="min-w-0 text-xs text-gray-400 sm:flex sm:items-center sm:gap-2">
                {name}
                <input type="date" value={day} onChange={(e) => setDay(e.target.value)} min={min} className="input text-sm text-white px-3 max-sm:mt-1 sm:w-40" />
              </label>
            ))}
          </div>
        </div>

        <DataTable
          columns={columns}
          data={logs}
          isLoading={isLoading}
          from={{ query: logQuery, what: 'the audit log' }}
          searchPlaceholder="Search by user, action, or resource..."
          searchKeys={['user_name', 'action', 'resource_name', 'resource_type']}
          onRowClick={(row) => setSelectedLog(row)}
          emptyMessage="Nothing in the log yet"
          isFiltered={hasActiveFilters}
          onClear={clear}
          exportFilename="audit-logs"
          pages={{
            asked, ask, total: auditData?.data?.total ?? 0, isOld: isPlaceholderData,
            every: () => everyPage<AuditLogEntry>(200, (page) => adminApi.getAuditLogs({ ...wanted, page, page_size: 200 }).then(({ data }) => ({ rows: data.logs, total: data.total }))),
          }}
        />
      </div>

      {/* Audit Log Detail Panel */}
      <SlidePanel
        isOpen={!!selectedLog}
        onClose={() => setSelectedLog(null)}
        title="Audit Log Detail"
      >
        {selectedLog && (
          <AuditLogDetail entry={selectedLog} ids={orders ?? {}} />
        )}
      </SlidePanel>
    </div>
  )
}

function AuditLogDetail({ entry, ids }: { entry: AuditLogEntry; ids: Record<string, string> }) {
  const details = auditDetails(entry.details)
  // What it does not have has no line
  const facts: [name: string, value: ReactNode][] = [
    ['Time', formatDateTime(entry.created_at)], ['User', whoDid(entry)], ['Role', roleOf(entry)],
    [entry.resource_type_name ?? 'Resource', entry.resource_name && <LinkedNumbers line={whichOne(entry)!} ids={ids} />], ['Resource ID', entry.resource_id], ['IP Address', entry.ip_address],
  ]

  return (
    <div className="space-y-4">
      {/* Action badge */}
      <div className={`inline-flex px-3 py-1.5 rounded text-sm font-medium ${getActionColor(entry.action)} ${getActionBg(entry.action)}`}>
        {entry.action_name}
      </div>

      <div className="space-y-3">
        {facts.filter(([, value]) => value).map(([name, value]) => (
          <DetailRow key={name} label={name}><span className="text-white text-sm text-right min-w-0 [overflow-wrap:anywhere]">{value}</span></DetailRow>
        ))}
      </div>

      {details.length > 0 && (
        <div>
          <h3 className="text-sm font-medium text-gray-400 mb-2">Details</h3>
          <div className="bg-midnight-deep border border-midnight-purple/30 rounded-lg p-3 space-y-3">
            {details.map(({ name, value }) => (
              <DetailRow key={name} label={name}>
                {isInDiscord(value) ? (
                  <a href={value} target="_blank" rel="noopener noreferrer" className="inline-flex min-h-[44px] items-center text-wow-gold text-sm hover:underline">Open in Discord</a>
                ) : <span className="text-white text-sm text-right min-w-0 [overflow-wrap:anywhere]">{value}</span>}
              </DetailRow>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
