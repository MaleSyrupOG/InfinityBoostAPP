import PageTitle from '../../components/PageTitle'
import { counted, dayBegins, dayEnds, dayOf, formatCount, formatDuration, formatPercent } from '../../utils/format'
import { useQuery } from '@tanstack/react-query'
import { useSearchParams } from 'react-router'
import { motion, type Variants } from 'framer-motion'
import { TrendingUp, TrendingDown } from 'lucide-react'
import { useAuth } from '../../context/AuthContext'
import { hasRole } from '../../services/api/auth'
import { ordersApi } from '../../services/api'
import CompletionsTrendChart from '../../components/booster/charts/CompletionsTrendChart'
import RatingTrendChart from '../../components/booster/charts/RatingTrendChart'
import ResponseTimeTrendChart from '../../components/booster/charts/ResponseTimeTrendChart'
import EarningsTrendChart from '../../components/booster/charts/EarningsTrendChart'
import RankingCard from '../../components/booster/RankingCard'
import DateRangeFilter from '../../components/booster/DateRangeFilter'
import { Tabs, tabPanel } from '../../components/admin/shared'
import EmptyState from '../../components/EmptyState'
import BlockTitle from '../../components/ui/BlockTitle'
import StatCard, { StatCards } from '../../components/ui/StatCard'
import { ROUTES } from '../../constants/routes'
import { FailedQuery } from '../../components/ui/QueryError'

interface DeltaBadgeProps {
  delta: number | null
  invertColor?: boolean
}

function DeltaBadge({ delta, invertColor = false }: DeltaBadgeProps) {
  if (delta === null) return null

  const isPositive = delta > 0
  const isGood = invertColor ? !isPositive : isPositive
  const Icon = isPositive ? TrendingUp : TrendingDown

  return (
    <span className={`inline-flex items-center gap-1 text-xs font-semibold ${isGood ? 'text-green-400' : 'text-red-400'}`}>
      <Icon size={12} />
      {formatPercent(delta, true)}
    </span>
  )
}

const containerVariants: Variants = {
  hidden: { opacity: 0 },
  visible: {
    opacity: 1,
    transition: { staggerChildren: 0.1 },
  },
}

const itemVariants: Variants = {
  hidden: { opacity: 0, y: 10 },
  visible: { opacity: 1, y: 0, transition: { duration: 0.4, ease: 'easeOut' } },
}

function getDefaultDates(): { start: string; end: string } {
  const now = new Date()
  const start = new Date(now)
  start.setDate(start.getDate() - 84) // 12 weeks
  return { start: dayOf(start), end: dayOf(now) }
}

interface ChartCardProps {
  title: string
  delta: number | null
  invertDeltaColor?: boolean
  children: React.ReactNode
}

function ChartCard({ title, delta, invertDeltaColor, children }: ChartCardProps) {
  return (
    <motion.section variants={itemVariants} aria-label={title} className="card p-4 sm:p-6 min-w-0">
      <div className="flex items-baseline justify-between gap-3">
        <BlockTitle>{title}</BlockTitle>
        <DeltaBadge delta={delta} invertColor={invertDeltaColor} />
      </div>
      <div className="h-[250px]">
        {children}
      </div>
    </motion.section>
  )
}

const TABS = [{ id: 'overview', name: 'Overview' }, { id: 'trends', name: 'Trends' }] as const

const NO_FIGURES = (
  <EmptyState
    variant="generic" title="No Figures Yet" description="They start with your first completed order."
    action={{ label: 'See Available Orders', href: ROUTES.boosterQueue }}
  />
)

export default function PerformancePage() {
  const { isAuthenticated, user } = useAuth()
  const [searchParams, setSearchParams] = useSearchParams()

  const activeTab = searchParams.get('tab') === 'trends' ? 'trends' : 'overview'
  const defaults = getDefaultDates()
  const startDate = searchParams.get('start') || defaults.start
  const endDate = searchParams.get('end') || defaults.end
  const granularity = searchParams.get('granularity') === 'month' ? 'month' : 'week'

  const enabled = isAuthenticated && (hasRole(user, 'booster') || hasRole(user, 'admin'))

  const performanceQuery = useQuery({
    queryKey: ['booster-performance'],
    queryFn: () => ordersApi.getMyPerformance(),
    enabled,
    refetchInterval: 30000,
  })

  const trendsQuery = useQuery({
    queryKey: ['booster-performance-trends', startDate, endDate, granularity],
    queryFn: () => ordersApi.getMyPerformanceTrends({
      start_date: dayBegins(startDate), end_date: dayEnds(endDate), granularity, time_zone: Intl.DateTimeFormat().resolvedOptions().timeZone,
    }),
    enabled: enabled && activeTab === 'trends',
    staleTime: 60000,
  })

  const { data: placesData, isLoading: placesLoading } = useQuery({
    queryKey: ['booster-places'],
    queryFn: () => ordersApi.getMyPlaces(),
    enabled: enabled && activeTab === 'trends',
    refetchInterval: 300000,
  })

  const perf = performanceQuery.data?.data
  const trends = trendsQuery.data?.data
  const comparison = trends?.comparison
  const places = placesData?.data
  const hasNone = !!perf && !perf.total_completions  // no dates would have anything

  function setTab(tab: string) {
    const params = new URLSearchParams(searchParams)
    params.set('tab', tab)
    setSearchParams(params, { replace: true })
  }

  function updateDateParams(start: string, end: string) {
    const params = new URLSearchParams(searchParams)
    params.set('start', start)
    params.set('end', end)
    setSearchParams(params, { replace: true })
  }

  function updateGranularity(g: 'week' | 'month') {
    const params = new URLSearchParams(searchParams)
    params.set('granularity', g)
    setSearchParams(params, { replace: true })
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <PageTitle />
        <Tabs label="What to look at" tabs={TABS} open={activeTab} onOpen={setTab} panel="performance" />
      </div>

      <div {...tabPanel('performance', activeTab)}>
        {activeTab === 'overview' && (performanceQuery.isLoadingError ? <FailedQuery query={performanceQuery} what="your performance" /> : hasNone ? NO_FIGURES : (
          <StatCards className="lg:grid-cols-4">
            <StatCard label="Completed Orders" value={perf && formatCount(perf.total_completions)} />
            <StatCard label="Average Rating" value={perf?.average_rating?.toFixed(1)} note={!!perf?.review_count && counted(perf.review_count, 'review')} />
            <StatCard label="Response Time" value={perf?.avg_response_time_minutes != null ? formatDuration(perf.avg_response_time_minutes) : null} note="to answer an order" />
            <StatCard label="Acceptance Rate" value={perf?.acceptance_rate != null ? formatPercent(perf.acceptance_rate * 100) : null} note="of the orders offered to you" />
          </StatCards>
        ))}

        {activeTab === 'trends' && hasNone && NO_FIGURES}
        {activeTab === 'trends' && !hasNone && (
          <motion.div
            variants={containerVariants}
            initial="hidden"
            animate="visible"
            className="space-y-6"
          >
            <motion.div variants={itemVariants}>
              <DateRangeFilter
                startDate={startDate}
                endDate={endDate}
                granularity={granularity}
                onStartDateChange={(v) => updateDateParams(v, endDate)}
                onEndDateChange={(v) => updateDateParams(startDate, v)}
                onGranularityChange={updateGranularity}
                onApplyPreset={updateDateParams}
              />
            </motion.div>

            {trendsQuery.isLoading ? (
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                {[...Array(4)].map((_, i) => (
                  <div key={i} className="card h-[300px] animate-pulse" />
                ))}
              </div>
            ) : trendsQuery.isLoadingError ? (
              <FailedQuery query={trendsQuery} what="your performance" />
            ) : (trends?.data?.length ?? 0) === 0 ? (
              <EmptyState variant="generic" title="Nothing in These Dates" description="None of your orders was completed then. Try other dates." />
            ) : (
              <>
                <motion.div
                  variants={containerVariants}
                  initial="hidden"
                  animate="visible"
                  className="grid grid-cols-1 lg:grid-cols-2 gap-4"
                >
                  <ChartCard title="Completed Orders" delta={comparison?.completions_delta ?? null}>
                    <CompletionsTrendChart data={trends?.data ?? []} granularity={granularity} />
                  </ChartCard>
                  <ChartCard title="Average Rating" delta={comparison?.rating_delta ?? null}>
                    <RatingTrendChart data={trends?.data ?? []} granularity={granularity} />
                  </ChartCard>
                  <ChartCard title="Response Time" delta={comparison?.response_time_delta ?? null} invertDeltaColor>
                    <ResponseTimeTrendChart data={trends?.data ?? []} granularity={granularity} />
                  </ChartCard>
                  <ChartCard title="Earnings" delta={comparison?.earnings_delta ?? null}>
                    <EarningsTrendChart data={trends?.data ?? []} granularity={granularity} />
                  </ChartCard>
                </motion.div>

                {placesLoading ? (
                  <div className="card h-[180px] animate-pulse" />
                ) : places ? (
                  <motion.div variants={itemVariants}>
                    <RankingCard places={places} />
                  </motion.div>
                ) : null}
              </>
            )}
          </motion.div>
        )}
      </div>
    </div>
  )
}
