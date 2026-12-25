import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { customerApi } from '../../services/api'
import { QUERY_KEYS } from '../../constants/queryKeys'
import { SEO } from '../../components/SEO'
import EmptyState from '../../components/EmptyState'
import TierBadge from '../../components/advertiser/TierBadge'

const TRIGGER_LABELS: Record<string, string> = {
  order_completion: 'Order Completion',
  scheduled_evaluation: 'Scheduled Evaluation',
  admin_override: 'Admin Override',
  system_migration: 'System Migration',
}

const TIER_SORT_ORDER: Record<string, number> = {
  bronze: 1,
  silver: 2,
  gold: 3,
  platinum: 4,
  diamond: 5,
}

function getBorderColor(oldTier: string, newTier: string, trigger: string): string {
  if (trigger === 'admin_override') return 'border-purple-500'
  const oldOrder = TIER_SORT_ORDER[oldTier] ?? 0
  const newOrder = TIER_SORT_ORDER[newTier] ?? 0
  if (newOrder > oldOrder) return 'border-green-500'
  return 'border-gray-500'
}

function formatDate(dateStr: string): string {
  return new Date(dateStr).toLocaleDateString('en-US', {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

function capitalize(str: string): string {
  return str.charAt(0).toUpperCase() + str.slice(1)
}

function CustomerTierHistoryPage() {
  const [page, setPage] = useState(1)

  const { data: historyData, isLoading, isError, refetch } = useQuery({
    queryKey: QUERY_KEYS.customerTierHistory(page),
    queryFn: () => customerApi.getTierHistory(page),
  })

  const { data: tierData } = useQuery({
    queryKey: QUERY_KEYS.customerTier,
    queryFn: () => customerApi.getTierProgress(),
    staleTime: 60000,
  })

  const history = historyData?.data
  const tierBenefits = tierData?.data?.tier_benefits

  const tierColorMap: Record<string, string> = {}
  if (tierBenefits) {
    for (const b of tierBenefits) {
      tierColorMap[b.tier] = b.color
    }
  }

  function getTierColor(tier: string): string {
    return tierColorMap[tier] ?? '#888'
  }

  const totalPages = history ? Math.ceil(history.total_count / history.page_size) : 0

  return (
    <div className="py-8 sm:py-12">
      <SEO title="Loyalty Tier History" description="View your loyalty tier change history." keywords="tier, history, loyalty" noIndex />

      <div className="container mx-auto px-4">
        <div className="card p-6">
          <h2 className="text-xl font-bold mb-4">Loyalty Tier History</h2>

          {isLoading ? (
            <div className="space-y-4">
              {[...Array(3)].map((_, i) => (
                <div key={i} className="h-16 bg-wow-accent rounded-lg animate-pulse" />
              ))}
            </div>
          ) : isError ? (
            <div className="text-center py-8">
              <div className="text-red-400 mb-2">Failed to load tier history.</div>
              <button type="button" onClick={() => refetch()} className="text-sm text-wow-gold hover:underline">
                Try again
              </button>
            </div>
          ) : history && history.items.length > 0 ? (
            <>
              <div role="list" className="space-y-3">
                {history.items.map((item) => (
                  <div
                    key={item.id}
                    role="listitem"
                    className={`border-l-4 ${getBorderColor(item.old_tier, item.new_tier, item.trigger)} bg-wow-card rounded-r-lg p-4`}
                  >
                    <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
                      <div className="flex items-center gap-3 flex-wrap">
                        <TierBadge
                          tier={capitalize(item.old_tier)}
                          color={getTierColor(item.old_tier)}
                          size="sm"
                        />
                        <span className="text-gray-400">&rarr;</span>
                        <TierBadge
                          tier={capitalize(item.new_tier)}
                          color={getTierColor(item.new_tier)}
                          size="sm"
                        />
                        <span className="text-xs text-gray-500 px-2 py-0.5 bg-wow-accent rounded">
                          {TRIGGER_LABELS[item.trigger] ?? item.trigger}
                        </span>
                      </div>
                      <span className="text-sm text-gray-500 shrink-0">{formatDate(item.created_at)}</span>
                    </div>
                    {item.reason && (
                      <div className="text-sm text-gray-400 mt-2">{item.reason}</div>
                    )}
                  </div>
                ))}
              </div>

              {totalPages > 1 && (
                <div className="flex items-center justify-between pt-4">
                  <button
                    type="button"
                    onClick={() => setPage((p) => Math.max(1, p - 1))}
                    disabled={page <= 1}
                    className="text-sm text-wow-gold hover:underline disabled:text-gray-500 disabled:no-underline disabled:cursor-not-allowed"
                  >
                    Previous
                  </button>
                  <span className="text-sm text-gray-400">
                    Page {page} of {totalPages}
                  </span>
                  <button
                    type="button"
                    onClick={() => setPage((p) => p + 1)}
                    disabled={page >= totalPages}
                    className="text-sm text-wow-gold hover:underline disabled:text-gray-500 disabled:no-underline disabled:cursor-not-allowed"
                  >
                    Next
                  </button>
                </div>
              )}
            </>
          ) : (
            <EmptyState
              variant="earnings"
              title="No tier changes yet"
              description="Keep completing orders to advance your loyalty tier!"
            />
          )}
        </div>
      </div>
    </div>
  )
}

export default CustomerTierHistoryPage
