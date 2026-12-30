import PageTitle from '../../components/PageTitle'
import StatusBadge from '../../components/ui/StatusBadge'
import { counted, formatGold } from '../../utils/format'
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useAuth } from '../../context/AuthContext'
import { hasRole } from '../../services/api/auth'
import { advertiserApi } from '../../services/api'
import type { CommissionEntry } from '../../services/api'
import EmptyState from '../../components/EmptyState'
import OrderNumber from '../../components/OrderNumber'
import RowCard from '../../components/ui/RowCard'
import { useIsPhone } from '../../hooks/useIsPhone'
import { parseDiscordRoles } from '../../utils/discord'
import { soldAs } from '../../utils/status'

interface SectionCardProps {
  title: string
  count: number
  totalCommissionGold: number
  colorClass: string
  bgClass: string
}

function SectionCard({ title, count, totalCommissionGold, colorClass, bgClass }: SectionCardProps) {
  return (
    <div className={`${bgClass} rounded-lg p-4 text-center`}>
      <div className={`text-3xl font-bold ${colorClass}`}>
        {formatGold(totalCommissionGold)}
      </div>
      <div className="text-gray-400 mt-1">{title}</div>
      <div className="text-gray-500 text-sm mt-0.5">{counted(count, 'order')}</div>
    </div>
  )
}

interface EntryRowProps {
  entry: CommissionEntry
}

function EntryRow({ entry }: EntryRowProps) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 py-2 border-b border-gray-700 last:border-b-0">
      <div className="flex items-center gap-3 min-w-0">
        <OrderNumber number={entry.order_number} className="text-sm shrink-0" />
        <span className="text-sm text-gray-400 truncate">{soldAs(entry)}</span>
      </div>
      <div className="flex items-center gap-3 shrink-0">
        <span className="text-sm text-gray-400">{formatGold(entry.order_gold)}</span>
        <span className="text-sm text-gray-500">{entry.commission_rate_display}</span>
        <span className="text-wow-gold font-bold text-sm">{formatGold(entry.commission_gold)}</span>
        <StatusBadge status={entry.status} />
      </div>
    </div>
  )
}

interface CollapsibleSectionProps {
  title: string
  colorClass: string
  entries: CommissionEntry[]
}

function CollapsibleSection({ title, colorClass, entries }: CollapsibleSectionProps) {
  const [expanded, setExpanded] = useState(false)
  const isPhone = useIsPhone()

  return (
    <div className="card">
      <button
        type="button"
        onClick={() => setExpanded((prev) => !prev)}
        className="w-full flex items-center justify-between p-4 text-left hover:bg-wow-accent/30 transition-colors rounded-lg"
      >
        <span className={`font-bold ${colorClass}`}>{title}</span>
        <span className="text-gray-400 text-sm">
          {counted(entries.length, 'entry', 'entries')} {expanded ? '▾' : '▸'}
        </span>
      </button>
      {expanded && (
        <div className="px-4 pb-4">
          {entries.length > 0 && isPhone ? (
            <ul className="space-y-3">
              {entries.map((entry) => (
                <RowCard
                  key={entry.order_id}
                  title={<OrderNumber number={entry.order_number} />}
                  corner={<StatusBadge status={entry.status} />}
                  lines={[
                    { name: 'Service', value: soldAs(entry) },
                    { name: 'Gold', value: formatGold(entry.order_gold) },
                    { name: 'Commission', value: <><span className="font-bold text-wow-gold">{formatGold(entry.commission_gold)}</span> ({entry.commission_rate_display})</> },
                  ]}
                />
              ))}
            </ul>
          ) : entries.length > 0 ? (
            <div>
              {entries.map((entry) => (
                <EntryRow key={entry.order_id} entry={entry} />
              ))}
            </div>
          ) : (
            <EmptyState
              variant="earnings"
              title={`No ${title}`}
              description={`No commission entries in ${title.toLowerCase()} status.`}
            />
          )}
        </div>
      )}
    </div>
  )
}

export default function CommissionPipelinePage() {
  const { isAuthenticated, user } = useAuth()

  const hasAccess = isAuthenticated && (
    hasRole(user, 'advertiser') || hasRole(user, 'admin') ||
    parseDiscordRoles(user?.discord_roles).includes(import.meta.env.VITE_ADVERTISER_ROLE_ID)
  )

  const { data, isLoading, isError, refetch } = useQuery({
    queryKey: ['advertiser-commission-pipeline'],
    queryFn: () => advertiserApi.getCommissionPipeline(),
    enabled: hasAccess,
    refetchInterval: 10000,
    placeholderData: (prev) => prev,
  })

  const pipeline = data?.data

  return (
    <div className="space-y-6">
      <div className="card p-6">
        <div className="flex items-center justify-between mb-4">
          <PageTitle />
          {pipeline && (
            <div className="flex items-center gap-2">
              <span className="text-sm text-gray-400">Tier:</span>
              <span className="text-sm font-bold text-wow-gold">{pipeline.current_tier}</span>
              <span className="text-sm text-gray-500">({pipeline.current_rate_display})</span>
            </div>
          )}
        </div>

        {isLoading ? (
          <div className="space-y-6">
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              {[...Array(3)].map((_, i) => (
                <div key={i} className="bg-wow-accent rounded-lg p-4 h-20 animate-pulse" />
              ))}
            </div>
          </div>
        ) : isError ? (
          <div className="text-center py-8">
            <div className="text-red-400 mb-2">Failed to load commission data.</div>
            <button
              type="button"
              onClick={() => refetch()}
              className="text-sm text-wow-gold hover:underline"
            >
              Try again
            </button>
          </div>
        ) : pipeline ? (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <SectionCard
              title="Pending Commissions"
              count={pipeline.pending.count}
              totalCommissionGold={pipeline.pending.total_commission_gold}
              colorClass="text-yellow-400"
              bgClass="bg-wow-accent"
            />
            <SectionCard
              title="Confirmed Commissions"
              count={pipeline.confirmed.count}
              totalCommissionGold={pipeline.confirmed.total_commission_gold}
              colorClass="text-blue-400"
              bgClass="bg-wow-accent"
            />
            <SectionCard
              title="Paid Commissions"
              count={pipeline.paid.count}
              totalCommissionGold={pipeline.paid.total_commission_gold}
              colorClass="text-green-400"
              bgClass="bg-wow-accent"
            />
          </div>
        ) : null}
      </div>

      {pipeline && (
        <>
          <CollapsibleSection
            title="Pending Commissions"
            colorClass="text-yellow-400"
            entries={pipeline.pending.entries}
          />
          <CollapsibleSection
            title="Confirmed Commissions"
            colorClass="text-blue-400"
            entries={pipeline.confirmed.entries}
          />
          <CollapsibleSection
            title="Paid Commissions"
            colorClass="text-green-400"
            entries={pipeline.paid.entries}
          />
        </>
      )}
    </div>
  )
}
