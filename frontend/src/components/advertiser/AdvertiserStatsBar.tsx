import { formatGold } from '../../utils/format'
import { useQuery } from '@tanstack/react-query'
import { Package, CheckCircle, Coins, HandCoins, Wallet } from 'lucide-react'
import { motion, Variants } from 'framer-motion'
import { advertiserApi } from '../../services/api'
import { useAuth } from '../../context/AuthContext'
import TierBadge from './TierBadge'
import { parseDiscordRoles } from '../../utils/discord'
import { hasRole } from '../../services/api/auth'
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

function AdvertiserStatsBar() {
  const { isAuthenticated, user } = useAuth()

  const hasAccess = isAuthenticated && (
    hasRole(user, 'advertiser') || hasRole(user, 'admin') ||
    parseDiscordRoles(user?.discord_roles).includes(import.meta.env.VITE_ADVERTISER_ROLE_ID)
  )

  const { data: earningsData } = useQuery({
    queryKey: ['advertiser-earnings'],
    queryFn: () => advertiserApi.getEarnings(),
    enabled: hasAccess,
  })

  const { data: tierData } = useQuery({
    queryKey: ['advertiser-tier'],
    queryFn: () => advertiserApi.getTierProgress(),
    enabled: hasAccess,
    refetchInterval: 30000,
  })

  const earnings = earningsData?.data
  const tier = tierData?.data
  // The gold of their customers that no admin has yet, and what they were paid of more
  const toHandOver = earnings?.to_hand_over?.orders ? earnings.to_hand_over : null
  const owes = earnings?.owes ?? 0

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

  return (
    <div className="px-6 py-4 border-b border-midnight-purple/20 bg-midnight-deep/30 backdrop-blur-md relative z-10">
      <motion.div
        variants={containerVariants}
        initial="hidden"
        animate="visible"
        className="space-y-4"
      >
        {/* Compact Tier Badge */}
        <motion.div variants={itemVariants} className="flex items-center gap-3">
          {tier ? (
            <>
              <TierBadge tier={tier.current_tier_display} color={tier.current_color} size="sm" />
              <span className="text-sm text-gray-400">{tier.current_rate_display}</span>
            </>
          ) : (
            <span className="text-sm text-gray-400">Loading tier...</span>
          )}
        </motion.div>

        {/* Stats Grid */}
        <div className={`grid grid-cols-2 gap-4 ${toHandOver ? 'md:grid-cols-5' : 'md:grid-cols-4'}`}>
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
              label={owes ? 'You Owe' : 'Unpaid'}
              value={formatGold(owes || (earnings?.unpaid ?? 0))}
              icon={Wallet}
              color={owes ? 'text-red-400' : 'text-yellow-400'}
            />
          </motion.div>
          {toHandOver && (
            <motion.div variants={itemVariants}>
              <StatCard
                label="To Hand Over"
                value={`${formatGold(toHandOver.gold)}, ${toHandOver.orders} order${toHandOver.orders === 1 ? '' : 's'}`}
                icon={HandCoins}
                color="text-red-400"
              />
            </motion.div>
          )}
        </div>
      </motion.div>
    </div>
  )
}

export default AdvertiserStatsBar
