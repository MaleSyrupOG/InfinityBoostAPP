import type { PayTo } from '../services/api'
import { formatGold, receiverName } from '../utils/format'

/** The step of paying an order that says which character gets the gold: the one that its Discord ticket says. */
export default function TradeStep({ gold, payTo }: { gold: number; payTo?: PayTo | null }) {
  if (!payTo) {
    return (
      <>
        <li>Wait for an admin in your Discord ticket: they will tell you which character receives the gold</li>
        <li>Trade <span className="text-wow-gold font-bold">{formatGold(gold)}</span> to that character</li>
      </>
    )
  }
  return (
    <li>
      Trade <span className="text-wow-gold font-bold">{formatGold(gold)}</span> to <strong className="text-white">{receiverName(payTo)}</strong>
    </li>
  )
}
