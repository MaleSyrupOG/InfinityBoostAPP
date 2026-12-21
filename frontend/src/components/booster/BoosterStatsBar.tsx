import { useQuery } from '@tanstack/react-query'
import { Package, Dice6, CheckCircle, LayoutList, ClipboardCheck, Wrench } from 'lucide-react'
import { motion, Variants } from 'framer-motion'
import { ordersApi, type Order } from '../../services/api'
import { useAuth } from '../../context/AuthContext'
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

function BoosterStatsBar() {
  const { isAuthenticated, user } = useAuth()
  const enabled = isAuthenticated && (hasRole(user, 'booster') || hasRole(user, 'admin'))

  const { data: confirmedData } = useQuery({
    queryKey: ['booster-orders', 'confirmed'],
    queryFn: () => ordersApi.list({ status: 'confirmed', booster_orders: true }),
    enabled,
  })

  const { data: inProgressData } = useQuery({
    queryKey: ['booster-orders', 'in_progress'],
    queryFn: () => ordersApi.list({ status: 'in_progress', booster_orders: true }),
    enabled,
  })

  const { data: completedData } = useQuery({
    queryKey: ['booster-orders', 'completed'],
    queryFn: () => ordersApi.list({ status: 'completed', booster_orders: true }),
    enabled,
  })

  const { data: rollingData } = useQuery({
    queryKey: ['rolling-orders'],
    queryFn: () => ordersApi.getActiveRolls(),
    enabled,
  })

  const { data: queueData } = useQuery({
    queryKey: ['orders', 'queue'],
    queryFn: () => ordersApi.getQueue(),
    enabled,
  })

  const { data: assignedData } = useQuery({
    queryKey: ['orders', 'assigned'],
    queryFn: () => ordersApi.getAssigned(),
    enabled,
  })

  const queueCount = queueData?.data?.length ?? 0
  const confirmedOrders: Order[] = confirmedData?.data?.orders ?? []
  const assemblingCount = confirmedOrders.filter(order => order.required_boosters > 1).length
  const assignedCount = new Set([
    ...confirmedOrders.filter(order => order.required_boosters === 1).map(order => order.id),
    ...(assignedData?.data ?? []).map(order => order.id),
  ]).size
  const activeCount = inProgressData?.data?.orders?.length ?? 0
  const rollingCount = rollingData?.data?.length ?? 0
  const completedCount = completedData?.data?.orders?.length ?? 0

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
        className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-4"
      >
        <motion.div variants={itemVariants}>
          <StatCard
            label="Available"
            value={queueCount}
            icon={LayoutList}
            color="text-blue-400"
          />
        </motion.div>
        <motion.div variants={itemVariants}>
          <StatCard
            label="Assembling"
            value={assemblingCount}
            icon={Wrench}
            color="text-blue-400"
          />
        </motion.div>
        <motion.div variants={itemVariants}>
          <StatCard
            label="Active"
            value={activeCount}
            icon={Package}
            color="text-wow-gold"
          />
        </motion.div>
        <motion.div variants={itemVariants}>
          <StatCard
            label="Rolling"
            value={rollingCount}
            icon={Dice6}
            color="text-purple-400"
          />
        </motion.div>
        <motion.div variants={itemVariants}>
          <StatCard
            label="Pending"
            value={assignedCount}
            icon={ClipboardCheck}
            color="text-amber-400"
          />
        </motion.div>
        <motion.div variants={itemVariants}>
          <StatCard
            label="Completed"
            value={completedCount}
            icon={CheckCircle}
            color="text-green-400"
          />
        </motion.div>
      </motion.div>
    </div>
  )
}

export default BoosterStatsBar
