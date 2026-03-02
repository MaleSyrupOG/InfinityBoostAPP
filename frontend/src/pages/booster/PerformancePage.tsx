import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router'
import { motion, type Variants } from 'framer-motion'
import { useAuth } from '../../context/AuthContext'
import { ordersApi } from '../../services/api'
import type { RecentCompletion } from '../../services/api'
import { SEO } from '../../components/SEO'
import { formatDate } from './shared/boosterHelpers'
import { Star } from 'lucide-react'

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
          className={i <= rating ? 'text-yellow-400 fill-yellow-400' : 'text-gray-600'}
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

export default function PerformancePage() {
  const { isAuthenticated, user } = useAuth()
  const queryClient = useQueryClient()

  const enabled = isAuthenticated && (user?.role === 'booster' || user?.role === 'admin')

  const { data, isLoading, isError } = useQuery({
    queryKey: ['booster-performance'],
    queryFn: () => ordersApi.getMyPerformance(),
    enabled,
    refetchInterval: 30000,
  })

  const perf = data?.data

  const hasData = perf && perf.total_completions > 0

  return (
    <div className="space-y-6">
      <SEO title="Performance" description="View your booster performance metrics." keywords="performance, metrics" noIndex />

      <div className="card p-6">
        <h2 className="text-xl font-bold mb-4">Performance Metrics</h2>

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
              Browse Available Orders →
            </Link>
          </div>
        ) : (
          <>
            {/* Summary Cards */}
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
                  value={perf.average_rating !== null ? `★ ${perf.average_rating.toFixed(1)}` : '—'}
                  subtitle={perf.review_count > 0 ? `${perf.review_count} reviews` : undefined}
                  color="text-yellow-400"
                />
              </motion.div>
              <motion.div variants={itemVariants}>
                <MetricCard
                  label="Avg Response Time"
                  value={perf.avg_response_time_minutes !== null ? `${perf.avg_response_time_minutes.toFixed(1)} min` : '—'}
                  subtitle="avg time"
                  color="text-blue-400"
                />
              </motion.div>
              <motion.div variants={itemVariants}>
                <MetricCard
                  label="Acceptance Rate"
                  value={perf.acceptance_rate !== null ? `${Math.round(perf.acceptance_rate * 100)}%` : '—'}
                  subtitle="rate"
                  color="text-green-400"
                />
              </motion.div>
            </motion.div>

            {/* Recent Completions */}
            <h3 className="text-lg font-bold mb-3">Recent Completions</h3>
            {perf.recent_completions.length > 0 ? (
              <div className="space-y-2">
                {perf.recent_completions.map((entry: RecentCompletion) => (
                  <div key={entry.order_id} className="flex items-center justify-between py-2 border-b border-gray-700">
                    <div className="flex items-center gap-3">
                      <span className="text-sm font-mono text-gray-300">{entry.order_number}</span>
                      <span className="text-sm text-gray-400">{entry.service_name}</span>
                    </div>
                    <div className="flex items-center gap-3">
                      {entry.completed_at && (
                        <span className="text-xs text-gray-500">{formatDate(entry.completed_at)}</span>
                      )}
                      {entry.rating !== null ? (
                        <StarRating rating={entry.rating} />
                      ) : (
                        <span className="text-xs text-gray-600 italic">no review</span>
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
      </div>
    </div>
  )
}
