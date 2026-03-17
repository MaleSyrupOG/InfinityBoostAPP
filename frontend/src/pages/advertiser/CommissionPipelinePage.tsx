import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useAuth } from '../../context/AuthContext'
import { hasRole } from '../../services/api/auth'
import { advertiserApi } from '../../services/api'
import type { CommissionEntry } from '../../services/api'
import EmptyState from '../../components/EmptyState'
import { SEO } from '../../components/SEO'
import { formatGold } from './shared/advertiserHelpers'
import { parseDiscordRoles } from '../../utils/discord'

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
      <div className="text-gray-500 text-sm mt-0.5">{count} order{count !== 1 ? 's' : ''}</div>
    </div>
  )
}

interface EntryRowProps {
  entry: CommissionEntry
}

function EntryRow({ entry }: EntryRowProps) {
  const statusBadge = (() => {
    switch (entry.status) {
      case 'pending':
      case 'confirmed':
      case 'rolling':
        return 'bg-yellow-500/20 text-yellow-400'
      case 'in_progress':
        return 'bg-blue-500/20 text-blue-400'
      case 'completed':
        return 'bg-green-500/20 text-green-400'
      default:
        return 'bg-gray-500/20 text-gray-400'
    }
  })()

  return (
    <div className="flex items-center justify-between py-2 border-b border-gray-700 last:border-b-0">
      <div className="flex items-center gap-3 min-w-0">
        <span className="text-sm font-mono text-gray-300 shrink-0">{entry.order_number}</span>
        <span className="text-sm text-gray-400 truncate">{entry.service_name ?? '[Custom]'}</span>
      </div>
      <div className="flex items-center gap-3 shrink-0">
        <span className="text-sm text-gray-400">{formatGold(entry.order_gold)}</span>
        <span className="text-sm text-gray-500">{entry.commission_rate_display}</span>
        <span className="text-wow-gold font-bold text-sm">{formatGold(entry.commission_gold)}</span>
        <span className={`px-2 py-0.5 rounded text-xs ${statusBadge}`}>
          {entry.status.replace('_', ' ')}
        </span>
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

  return (
    <div className="card">
      <button
        type="button"
        onClick={() => setExpanded((prev) => !prev)}
        className="w-full flex items-center justify-between p-4 text-left hover:bg-wow-accent/30 transition-colors rounded-lg"
      >
        <span className={`font-bold ${colorClass}`}>{title}</span>
        <span className="text-gray-400 text-sm">
          {entries.length} entr{entries.length !== 1 ? 'ies' : 'y'} {expanded ? '▾' : '▸'}
        </span>
      </button>
      {expanded && (
        <div className="px-4 pb-4">
          {entries.length > 0 ? (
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
      <SEO title="Commissions" description="View your commission pipeline." keywords="commissions, earnings" noIndex />

      <div className="card p-6">
        <div className="flex items-center justify-between mb-4">
          <h2 className="text-xl font-bold">Commission Pipeline</h2>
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
