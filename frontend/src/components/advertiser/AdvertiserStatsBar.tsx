import { useQuery } from '@tanstack/react-query'
import { Package, CheckCircle, Coins, Wallet } from 'lucide-react'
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

  return (
    <div className="px-6 py-4 border-b border-midnight-purple/20 bg-midnight-deep/30 backdrop-blur-md relative z-10">
      <motion.div 
        variants={containerVariants}
        initial="hidden"
        animate="visible"
        className="grid grid-cols-2 md:grid-cols-4 gap-4"
      >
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
            label="Earnings (30%)"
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
      </motion.div>

      {/* Gamification Progress Bar */}
      <motion.div 
        initial={{ opacity: 0, y: 10 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ delay: 0.4, duration: 0.5 }}
        className="mt-6 bg-wow-card border border-midnight-purple/20 rounded-xl p-4 relative overflow-hidden group shadow-[0_0_15px_rgba(0,0,0,0.5)]"
      >
        <div className="flex justify-between text-xs sm:text-sm text-midnight-silver mb-2">
            <span>Current Tier: <strong className="text-white">Silver (25%)</strong></span>
            <span>Next Tier: <strong className="text-wow-gold drop-shadow-md">Gold (30%)</strong> - Sell 150,000g more</span>
        </div>
        <div className="h-2.5 sm:h-3 bg-midnight-void/80 rounded-full overflow-hidden shadow-inner border border-midnight-purple/20">
            <motion.div 
              initial={{ width: 0 }}
              animate={{ width: "65%" }}
              transition={{ duration: 1.5, ease: "easeOut", delay: 0.6 }}
              className="h-full bg-gradient-to-r from-midnight-ethereal to-wow-gold relative" 
            >
              <div className="absolute inset-0 bg-white/20 animate-pulse" />
            </motion.div>
        </div>
      </motion.div>
    </div>
  )
}

export default AdvertiserStatsBar
