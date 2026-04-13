import { formatGold } from '../../../utils/admin'

interface BoosterPaysSummaryBarProps {
  totalUnpaid: number
  totalPaid: number
  pendingPayments: number
}

export default function BoosterPaysSummaryBar({ totalUnpaid, totalPaid, pendingPayments }: BoosterPaysSummaryBarProps) {
  return (
    <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
      <div className="bg-wow-accent/40 border border-gray-700/50 rounded-lg px-4 py-3">
        <div className="text-xs text-gray-400 uppercase tracking-wider">Total Unpaid</div>
        <div className="text-xl font-bold text-red-400 mt-1">{formatGold(totalUnpaid)}g</div>
      </div>
      <div className="bg-wow-accent/40 border border-gray-700/50 rounded-lg px-4 py-3">
        <div className="text-xs text-gray-400 uppercase tracking-wider">Total Paid</div>
        <div className="text-xl font-bold text-green-400 mt-1">{formatGold(totalPaid)}g</div>
      </div>
      <div className="bg-wow-accent/40 border border-gray-700/50 rounded-lg px-4 py-3">
        <div className="text-xs text-gray-400 uppercase tracking-wider">Pending Payouts</div>
        <div className="text-xl font-bold text-yellow-400 mt-1">{pendingPayments}</div>
      </div>
    </div>
  )
}
