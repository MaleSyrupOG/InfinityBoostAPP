import type { Order } from '../services/api'
import { formatGold } from './format'
import { SENT_THE_GOLD } from './status'

/** What whoever cancels their order, or their seat, has again, and how. It is read before they say yes. Discord says it of a seat (bot/seat_buttons.py). */
export function whatComesBack(order: Order): string {
  const balance = (order.affiliate_balance_used ?? 0) + (order.loyalty_balance_used ?? 0), who = order.collected_by
  return [
    who && who.has > 0 && `${who.name} has your ${formatGold(who.has)}. They hand it to an admin, who gives it back to you.`,
    who && !who.has && !order.payment_submitted_at && !order.gold_paid
      && `If you have already paid ${who.name}, press ${SENT_THE_GOLD} first, so that we know that your gold has to come back.`,
    order.gold_paid > 0 && `An admin gives you your ${formatGold(order.gold_paid)} back in the game.`,
    balance > 0 && `You have your ${formatGold(balance)} of balance again at once.`,
    !!order.affiliate_balance_used && 'If you owe gold as an affiliate, your affiliate balance pays that first.',
    order.status === 'pending' && order.payment_submitted_at && !order.gold_paid && !who?.has && 'If you sent its gold already, an admin gives it back when it arrives.',
  ].filter(Boolean).join(' ')
}

/** Of a seat whose run is over: the gold that it gives back is still on its way. What was balance is theirs at once. */
export const isOnItsWay = (order: Order) => !!order.refund && order.refund.status !== 'refunded'
