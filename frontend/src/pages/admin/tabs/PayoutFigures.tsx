import StatCard, { StatCards } from '../../../components/ui/StatCard'
import { formatGold } from '../../../utils/format'

/** What is owed, what was paid and the payouts that are open, for the boosters and for the advertisers. Undefined: it is not known yet. */
export default function PayoutFigures({ unpaid, paid, active }: { unpaid?: number; paid?: number; active?: number }) {
  return (
    <StatCards className="lg:grid-cols-3 max-lg:[&>:last-child]:col-span-2">
      <StatCard label="Total Unpaid" value={unpaid === undefined ? undefined : formatGold(unpaid)} color={unpaid ? 'text-red-400' : undefined} />
      <StatCard label="Total Paid" value={paid === undefined ? undefined : formatGold(paid)} color={paid ? 'text-wow-gold' : undefined} />
      <StatCard label="Active Payouts" value={active} color={active ? 'text-yellow-400' : undefined} />
    </StatCards>
  )
}
