import { useQuery } from '@tanstack/react-query'
import { Package, CheckCircle, Coins, Wallet, TrendingUp } from 'lucide-react'
import { motion, Variants } from 'framer-motion'
import { advertiserApi } from '../../services/api'
import { useAuth } from '../../context/AuthContext'
import { formatGold } from '../../pages/advertiser/shared/advertiserHelpers'
import type { LucideIcon } from 'lucide-react'

interface StatCardProps {
  label: string
  value: string | number
  icon: LucideIcon
  color: string
}

function StatCard({ label, value, icon: Icon, color }: StatCardProps) {
  return (
    <motion.div
      whileHover={{ y: -2, scale: 1.01 }}
      className="bg-wow-card border border-midnight-purple/20 hover:border-midnight-ethereal/40 shadow-lg rounded-xl px-4 py-4 flex items-center gap-4 transition-all duration-300 relative overflow-hidden group"
    >
      <div className="absolute inset-0 bg-gradient-to-br from-white/5 to-transparent opacity-0 group-hover:opacity-100 transition-opacity duration-300 pointer-events-none" />
      <div className={`p-2 rounded-lg bg-midnight-deep/50 text-gray-400 group-hover:${color} transition-colors duration-300 shrink-0`}>
        <Icon size={20} />
      </div>
      <div className="min-w-0 flex-1 relative z-10">
        <div className="text-xs text-midnight-silver/70 uppercase tracking-wider font-semibold mb-0.5">{label}</div>
        <div className={`text-xl font-bold ${color}`}>{value}</div>
      </div>
    </motion.div>
  )
}

const TIER_COLORS: Record<string, string> = {
  Bronze: 'text-amber-600',
  Silver: 'text-gray-300',
  Gold: 'text-wow-gold',
  Platinum: 'text-blue-200',
  Diamond: 'text-cyan-300',
}

const TIER_BAR_COLORS: Record<string, string> = {
  Bronze: 'from-amber-700 to-amber-500',
  Silver: 'from-gray-500 to-gray-300',
  Gold: 'from-yellow-600 to-wow-gold',
  Platinum: 'from-blue-400 to-blue-200',
  Diamond: 'from-cyan-500 to-cyan-300',
}

function AdvertiserStatsBar() {
  const { isAuthenticated, user } = useAuth()

  const hasAccess = isAuthenticated && (
    user?.role === 'advertiser' || user?.role === 'admin' ||
    (user?.discord_roles && JSON.parse(user.discord_roles).includes(import.meta.env.VITE_ADVERTISER_ROLE_ID))
  )

  const { data: earningsData } = useQuery({
    queryKey: ['advertiser-earnings'],
    queryFn: () => advertiserApi.getEarnings(),
    enabled: hasAccess,
  })

  const earnings = earningsData?.data

  const containerVariants: Variants = {
    hidden: { opacity: 0 },
    visible: {
      opacity: 1,
      transition: {
        staggerChildren: 0.1
      }
    }
  }

  const itemVariants: Variants = {
    hidden: { opacity: 0, y: 10 },
    visible: { opacity: 1, y: 0, transition: { duration: 0.4, ease: "easeOut" } }
  }

  const tierLabel = earnings?.current_tier ?? 'Bronze'
  const tierColor = TIER_COLORS[tierLabel] ?? 'text-wow-gold'
  const tierBarColor = TIER_BAR_COLORS[tierLabel] ?? 'from-amber-700 to-amber-500'
  const progressPct = earnings?.progress_percentage ?? 0

  return (
    <div className="px-6 py-4 border-b border-midnight-purple/20 bg-midnight-deep/30 backdrop-blur-md relative z-10">
      <motion.div
        variants={containerVariants}
        initial="hidden"
        animate="visible"
        className="space-y-4"
      >
        {/* Tier & Progress */}
        <motion.div variants={itemVariants} className="flex items-center gap-4">
          <div className="flex items-center gap-2">
            <TrendingUp size={18} className={tierColor} />
            <span className={`font-bold text-lg ${tierColor}`}>{tierLabel}</span>
            <span className="text-sm text-gray-400">({Math.round((earnings?.current_rate ?? 0.25) * 100)}%)</span>
          </div>
          <div className="flex-1 max-w-xs">
            <div className="h-2 bg-midnight-deep/80 rounded-full overflow-hidden">
              <motion.div
                className={`h-full rounded-full bg-gradient-to-r ${tierBarColor}`}
                initial={{ width: 0 }}
                animate={{ width: `${progressPct}%` }}
                transition={{ duration: 1, ease: "easeOut" }}
              />
            </div>
          </div>
          <span className="text-xs text-gray-400 shrink-0">
            {earnings?.gold_to_next_tier != null
              ? `${formatGold(earnings.gold_to_next_tier)} to next tier`
              : 'Max Tier'}
          </span>
        </motion.div>

        {/* Stats Grid */}
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          <motion.div variants={itemVariants}>
            <StatCard
              label="Total Orders"
              value={earnings?.total_orders ?? 0}
              icon={Package}
              color="text-wow-gold"
            />
          </motion.div>
          <motion.div variants={itemVariants}>
            <StatCard
              label="Completed"
              value={earnings?.completed_orders ?? 0}
              icon={CheckCircle}
              color="text-green-400"
            />
          </motion.div>
          <motion.div variants={itemVariants}>
            <StatCard
              label="Earnings"
              value={formatGold(earnings?.total_earnings ?? 0)}
              icon={Coins}
              color="text-wow-gold"
            />
          </motion.div>
          <motion.div variants={itemVariants}>
            <StatCard
              label="Unpaid"
              value={formatGold(earnings?.unpaid ?? 0)}
              icon={Wallet}
              color="text-yellow-400"
            />
          </motion.div>
        </div>
      </motion.div>
    </div>
  )
}

export default AdvertiserStatsBar
