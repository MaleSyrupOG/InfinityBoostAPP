import { dayBegins, dayEnds, dayOf, formatDateTime } from '../../utils/format'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useSearchParams } from 'react-router'
import { motion, type Variants } from 'framer-motion'
import { TrendingUp, TrendingDown } from 'lucide-react'
import { useAuth } from '../../context/AuthContext'
import { hasRole } from '../../services/api/auth'
import { ordersApi } from '../../services/api'
import type { RecentCompletion } from '../../services/api'
import { ROUTES } from '../../constants/routes'
import { SEO } from '../../components/SEO'
import { Star } from 'lucide-react'
import CompletionsTrendChart from '../../components/booster/charts/CompletionsTrendChart'
import RatingTrendChart from '../../components/booster/charts/RatingTrendChart'
import ResponseTimeTrendChart from '../../components/booster/charts/ResponseTimeTrendChart'
import EarningsTrendChart from '../../components/booster/charts/EarningsTrendChart'
import PercentileCard from '../../components/booster/PercentileCard'
import DateRangeFilter from '../../components/booster/DateRangeFilter'

interface StarRatingProps {
  rating: number
}

function StarRating({ rating }: StarRatingProps) {
  return (
    <span className="inline-flex items-center gap-0.5">
      {[1, 2, 3, 4, 5].map((i) => (
        <Star
          key={i}
          size={14}
          className={i <= rating ? 'text-yellow-400 fill-yellow-400' : 'text-gray-500'}
        />
      ))}
    </span>
  )
}

interface MetricCardProps {
  label: string
  value: string
  subtitle?: string
  color: string
}

function MetricCard({ label, value, subtitle, color }: MetricCardProps) {
  return (
    <motion.div
      whileHover={{ y: -2, scale: 1.01 }}
      className="bg-wow-accent rounded-lg p-4 text-center"
    >
      <div className={`text-3xl font-bold ${color}`}>{value}</div>
      <div className="text-gray-400 mt-1">{label}</div>
      {subtitle && <div className="text-xs text-gray-500 mt-0.5">{subtitle}</div>}
    </motion.div>
  )
}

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
      {isPositive ? '+' : ''}{delta.toFixed(1)}%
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
    <motion.div variants={itemVariants} className="bg-wow-accent rounded-lg p-4">
      <div className="flex items-center justify-between mb-2">
        <h4 className="text-sm font-semibold text-gray-300">{title}</h4>
        <DeltaBadge delta={delta} invertColor={invertDeltaColor} />
      </div>
      <div className="h-[250px]">
        {children}
      </div>
    </motion.div>
  )
}

export default function PerformancePage() {
  const { isAuthenticated, user } = useAuth()
  const queryClient = useQueryClient()
  const [searchParams, setSearchParams] = useSearchParams()

  const activeTab = searchParams.get('tab') || 'overview'
  const defaults = getDefaultDates()
  const startDate = searchParams.get('start') || defaults.start
  const endDate = searchParams.get('end') || defaults.end
  const granularity = (searchParams.get('granularity') as 'week' | 'month') || 'week'

  const enabled = isAuthenticated && (hasRole(user, 'booster') || hasRole(user, 'admin'))

  const { data, isLoading, isError } = useQuery({
    queryKey: ['booster-performance'],
    queryFn: () => ordersApi.getMyPerformance(),
    enabled,
    refetchInterval: 30000,
  })

  const { data: trendsData, isLoading: trendsLoading } = useQuery({
    queryKey: ['booster-performance-trends', startDate, endDate, granularity],
    queryFn: () => ordersApi.getMyPerformanceTrends({
      start_date: dayBegins(startDate), end_date: dayEnds(endDate), granularity, time_zone: Intl.DateTimeFormat().resolvedOptions().timeZone,
    }),
    enabled: enabled && activeTab === 'trends',
    staleTime: 60000,
  })

  const { data: percentilesData, isLoading: percentilesLoading } = useQuery({
    queryKey: ['booster-percentiles'],
    queryFn: () => ordersApi.getMyPercentiles(),
    enabled: enabled && activeTab === 'trends',
    refetchInterval: 300000,
  })

  const perf = data?.data
  const trends = trendsData?.data
  const comparison = trends?.comparison
  const percentiles = percentilesData?.data
  const hasData = perf && perf.total_completions > 0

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
      <SEO title="Performance" description="View your booster performance metrics." keywords="performance, metrics" noIndex />

      <div className="card p-6">
        <div className="flex items-center justify-between mb-6">
          <h2 className="text-xl font-bold">Performance Metrics</h2>
          <div className="flex bg-gray-800 rounded-lg overflow-hidden">
            <button
              onClick={() => setTab('overview')}
              className={`px-4 py-2 text-sm font-medium transition-colors ${
                activeTab === 'overview'
                  ? 'bg-wow-gold text-black'
                  : 'text-gray-400 hover:text-gray-200'
              }`}
            >
              Overview
            </button>
            <button
              onClick={() => setTab('trends')}
              className={`px-4 py-2 text-sm font-medium transition-colors ${
                activeTab === 'trends'
                  ? 'bg-wow-gold text-black'
                  : 'text-gray-400 hover:text-gray-200'
              }`}
            >
              Trends
            </button>
          </div>
        </div>

        {activeTab === 'overview' && (
          <>
            {isLoading ? (
              <div className="space-y-6">
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
                  {[...Array(4)].map((_, i) => (
                    <div key={i} className="bg-wow-accent rounded-lg p-4 h-20 animate-pulse" />
                  ))}
                </div>
                <div className="h-6 w-48 bg-wow-accent animate-pulse rounded" />
                <div className="space-y-2">
                  {[...Array(3)].map((_, i) => (
                    <div key={i} className="h-10 bg-wow-accent/50 animate-pulse rounded" />
                  ))}
                </div>
              </div>
            ) : isError ? (
              <div className="text-center py-8">
                <div className="text-red-400 mb-2">Failed to load performance data.</div>
                <button
                  onClick={() => queryClient.invalidateQueries({ queryKey: ['booster-performance'] })}
                  className="text-sm text-wow-gold hover:underline"
                >
                  Try again
                </button>
              </div>
            ) : !hasData ? (
              <div className="text-center py-12 border-2 border-dashed border-midnight-purple/30 rounded-xl bg-midnight-void/20">
                <div className="text-4xl mb-3">📊</div>
                <h3 className="text-lg font-bold text-white mb-2">No Performance Data Yet</h3>
                <p className="text-sm text-gray-400 max-w-xs mx-auto mb-4">
                  Complete your first order to start tracking your performance metrics. Head to the Available Queue to find orders!
                </p>
                <Link
                  to="/booster/queue"
                  className="inline-block text-sm text-wow-gold hover:underline font-semibold"
                >
                  Browse Available Orders
                </Link>
              </div>
            ) : (
              <>
                <motion.div
                  variants={containerVariants}
                  initial="hidden"
                  animate="visible"
                  className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 mb-6"
                >
                  <motion.div variants={itemVariants}>
                    <MetricCard
                      label="Total Completions"
                      value={String(perf.total_completions)}
                      subtitle="orders"
                      color="text-wow-gold"
                    />
                  </motion.div>
                  <motion.div variants={itemVariants}>
                    <MetricCard
                      label="Average Rating"
                      value={perf.average_rating !== null ? `${perf.average_rating.toFixed(1)}` : '\u2014'}
                      subtitle={perf.review_count > 0 ? `${perf.review_count} reviews` : undefined}
                      color="text-yellow-400"
                    />
                  </motion.div>
                  <motion.div variants={itemVariants}>
                    <MetricCard
                      label="Avg Response Time"
                      value={perf.avg_response_time_minutes !== null ? `${perf.avg_response_time_minutes.toFixed(1)} min` : '\u2014'}
                      subtitle="avg time"
                      color="text-blue-400"
                    />
                  </motion.div>
                  <motion.div variants={itemVariants}>
                    <MetricCard
                      label="Acceptance Rate"
                      value={perf.acceptance_rate !== null ? `${Math.round(perf.acceptance_rate * 100)}%` : '\u2014'}
                      subtitle="rate"
                      color="text-green-400"
                    />
                  </motion.div>
                </motion.div>

                <h3 className="text-lg font-bold mb-3">Recent Completions</h3>
                {perf.recent_completions.length > 0 ? (
                  <div className="space-y-2">
                    {perf.recent_completions.map((entry: RecentCompletion) => (
                      <div key={entry.order_id} className="flex items-center justify-between py-2 border-b border-gray-700">
                        <div className="flex items-center gap-3">
                          {entry.run_number
                        ? <Link to={ROUTES.boosterRaidRun(entry.run_number)} className="text-sm font-mono text-wow-gold hover:underline">{entry.order_number}</Link>
                        : <span className="text-sm font-mono text-gray-300">{entry.order_number}</span>}
                          <span className="text-sm text-gray-400">{entry.service_name}</span>
                        </div>
                        <div className="flex items-center gap-3">
                          {entry.completed_at && (
                            <span className="text-xs text-gray-500">{formatDateTime(entry.completed_at)}</span>
                          )}
                          {entry.rating !== null ? (
                            <StarRating rating={entry.rating} />
                          ) : (
                            <span className="text-xs text-gray-500 italic">no review</span>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                ) : (
                  <div className="text-center py-6 text-gray-500">No completed orders yet.</div>
                )}
              </>
            )}
          </>
        )}

        {activeTab === 'trends' && (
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

            {trendsLoading ? (
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                {[...Array(4)].map((_, i) => (
                  <div key={i} className="bg-wow-accent rounded-lg p-4 h-[300px] animate-pulse" />
                ))}
              </div>
            ) : (trends?.data?.length ?? 0) === 0 ? (
              <motion.div variants={itemVariants} className="text-center py-12 border-2 border-dashed border-midnight-purple/30 rounded-xl bg-midnight-void/20">
                <div className="text-4xl mb-3">📈</div>
                <h3 className="text-lg font-bold text-white mb-2">No trend data available for this period.</h3>
                <p className="text-sm text-gray-400 max-w-xs mx-auto mb-4">
                  Complete orders to start tracking your progress!
                </p>
                <Link
                  to="/booster/queue"
                  className="inline-block text-sm text-wow-gold hover:underline font-semibold"
                >
                  Browse Available Orders
                </Link>
              </motion.div>
            ) : (
              <>
                <motion.div
                  variants={containerVariants}
                  initial="hidden"
                  animate="visible"
                  className="grid grid-cols-1 lg:grid-cols-2 gap-4"
                >
                  <ChartCard title="Completions" delta={comparison?.completions_delta ?? null}>
                    <CompletionsTrendChart data={trends?.data ?? []} />
                  </ChartCard>
                  <ChartCard title="Average Rating" delta={comparison?.rating_delta ?? null}>
                    <RatingTrendChart data={trends?.data ?? []} />
                  </ChartCard>
                  <ChartCard title="Response Time" delta={comparison?.response_time_delta ?? null} invertDeltaColor>
                    <ResponseTimeTrendChart data={trends?.data ?? []} />
                  </ChartCard>
                  <ChartCard title="Earnings" delta={comparison?.earnings_delta ?? null}>
                    <EarningsTrendChart data={trends?.data ?? []} />
                  </ChartCard>
                </motion.div>

                {percentilesLoading ? (
                  <div className="bg-wow-accent rounded-lg p-5 h-[180px] animate-pulse" />
                ) : percentiles ? (
                  <motion.div variants={itemVariants}>
                    <PercentileCard percentiles={percentiles} />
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
