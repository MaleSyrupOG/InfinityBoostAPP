import type { PayTo } from '../services/api'
import { formatGold, receiverName } from '../utils/format'

/** The step of paying an order that says which character gets the gold: the one that its Discord ticket says. `hasTicket`: that
 *  ticket is open. Of an order that has just been made nobody knows it yet, and Discord can refuse to open it. */
export default function TradeStep({ gold, payTo, hasTicket }: { gold: number; payTo?: PayTo | null; hasTicket?: boolean }) {
  if (!payTo) {
    return (
      <>
        <li>
          Wait for an admin {hasTicket ? 'in your Discord ticket' : 'to write to you in Discord'}: they will tell you which character receives the gold
        </li>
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
