import { useLayoutEffect, useRef } from 'react'
import { Link } from 'react-router'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { seatsApi, type Order, type SeatOfOrder as Seat } from '../../services/api'
import { ROUTES } from '../../constants/routes'
import { useInPlace } from '../../hooks/useInPlace'
import { apiReason } from '../../utils/apiError'
import { BALANCE_KEYS } from '../../utils/balance'
import { formatDuration, formatGold, formatMoment, utcDate } from '../../utils/format'
import NotRight from './NotRight'
import { CANCEL_SEAT, CANNOT_COME, SALES_ARE_CLOSED, WAIT_FOR_A_SEAT } from '../../utils/status'

const Fact = ({ name, children }: { name: string; children: React.ReactNode }) => (
  <div className="flex flex-col sm:flex-row sm:justify-between gap-x-4 py-2 border-b border-midnight-void/40 last:border-0">
    <dt className="text-gray-400 shrink-0">{name}</dt>
    <dd className="sm:text-right break-words min-w-0">{children}</dd>
  </div>
)

/** Until when a seat is cancelled for its gold, for whatever shows one. */
export const untilWhen = ({ cancel_until }: Pick<Seat, 'cancel_until'>): string =>
  utcDate(cancel_until) > new Date() ? `Until ${formatMoment(cancel_until)}` : 'This seat can no longer be cancelled for gold'

const YOUR_ITEM: Record<string, string> = { given: 'you got your item', not_given: 'your item did not drop', their_fault: 'you could not receive your item' }

/** A seat that is paid, from the day before to the end of its run. */
function howItGoes(seat: Seat): string {
  if (['scheduled', 'in_progress'].includes(seat.run_status)) {
    if (seat.is_absent) return 'You said that you cannot come. Its leader knows it.'
    return seat.run_status === 'in_progress' ? 'It has started.' : 'Your seat is reserved.'
  }
  const died = `${seat.bosses_killed} of ${seat.bosses_total} bosses died`
  if (seat.run_status === 'completed') {
    if (seat.returned) return `This run is over: ${seat.is_absent ? 'you did not come' : died}. ${formatGold(seat.returned)} goes back to you. ${seat.return_why}.`
    return `This run is over: ${seat.is_absent ? 'you did not come, so its gold is not given back' : died}.`
  }
  const how = seat.is_absent ? 'you did not come' : [died, seat.item_result && YOUR_ITEM[seat.item_result]].filter(Boolean).join(' and ')
  return `By the report of its leader, ${how}. An admin looks at it and closes the run.`
}

/** What its customer has to know now. Discord says the same (bot/seat_buttons.py). */
function howItIs(order: Order, seat: Seat, why?: string | null): string {
  if (order.status === 'cancelled') {
    return seat.run_status === 'cancelled' ? 'This run is cancelled, and your seat with it.' : `This seat is cancelled.${why ? ` Reason: ${why}` : ''}`
  }
  if (order.status !== 'pending') return howItGoes(seat)
  if (seat.no_seat_left) return `${seat.no_seat_left}. An admin looks at your payment and gives your gold back.`
  if (order.payment_submitted_at) return 'The seat is yours when an admin confirms your payment.'
  if (seat.hold) return `${WAIT_FOR_A_SEAT} You will read here if it is free, and no time to pay runs meanwhile.`
  if (!seat.can_pay) return `${SALES_ARE_CLOSED}${order.gold_paid ? ` An admin decides about the ${formatGold(order.gold_paid)} that arrived.` : ''}`
  return 'It is not yours until its payment is confirmed.'
}

/** Who leads it, and who invites them or how they get in. Once the run is over, or if they cancelled, nobody invites them. */
function whoInvites(order: Order, seat: Seat): string {
  if (seat.gets_in) return [seat.leader, seat.gets_in].filter(Boolean).join('. ')
  if (!seat.leader) return 'Nobody yet'
  const invites = seat.leader_character && order.status !== 'cancelled' && ['scheduled', 'in_progress'].includes(seat.run_status)
  return invites ? `${seat.leader}. ${seat.leader_character} invites you in the game` : seat.leader
}

/** The seat of an order in the run of a raid: when it is, who leads it, and the two ways of not going. `isTheirs`: whoever reads it is the
 *  customer, and not an admin. `why` it was cancelled, if somebody said it. */
export default function SeatOfOrder({ order, seat, isTheirs, why, onChange }: {
  order: Order; seat: Seat; isTheirs: boolean; why?: string | null; onChange: () => void
}) {
  const client = useQueryClient()
  const asks = useInPlace(), section = useRef<HTMLElement>(null)
  const cancels = seat.can_cancel, isOffered = isTheirs && (cancels || !!seat.can_say_absent)
  const change = useMutation({
    mutationFn: () => (cancels ? seatsApi.cancel : seatsApi.absent)(seat.run_number),
    onSuccess: () => {
      asks.close()
      toast.success(cancels ? 'Your seat is cancelled' : 'Whoever leads the run knows that you cannot come')
    },
    onError: (error) => toast.error('Nothing was changed', { description: apiReason(error, 'Try again.') }),
    // Also after an error: the limit can have passed while the page was open
    onSettled: () => {
      onChange()
      for (const queryKey of [['orders'], ['customer-orders'], ['raid-run'], ['raid-seat'], ...BALANCE_KEYS]) void client.invalidateQueries({ queryKey })
    },
  })
  // Once the order is read again its button is not there. Whoever had it goes on from their seat, which says how it is now
  const hadIt = asks.isOpen || !change.isIdle
  useLayoutEffect(() => {
    if (!isOffered && hadIt && document.activeElement === document.body) section.current?.focus({ preventScroll: true })
  }, [isOffered, hadIt])
  const objects = useMutation({ mutationFn: (text: string) => seatsApi.isWrong(seat.run_number, text), onSettled: onChange })
  const balance = (order.affiliate_balance_used ?? 0) + (order.loyalty_balance_used ?? 0)
  const back = [
    order.gold_paid > 0 && `An admin gives you your ${formatGold(order.gold_paid)} back in the game.`,
    balance > 0 && `You have your ${formatGold(balance)} of balance again at once.`,
    !!order.affiliate_balance_used && 'If you owe gold as an affiliate, your affiliate balance pays that first.',
    order.status === 'pending' && order.payment_submitted_at && !order.gold_paid && 'If you sent its gold already, an admin gives it back when it arrives.',
  ].filter(Boolean).join(' ')

  return (
    <section ref={section} tabIndex={-1} aria-label="Your seat" className="min-w-0 outline-none">
      <h3 className="text-base sm:text-lg font-bold">Your seat in <Link to={ROUTES.raidRun(seat.run_number)} className="text-wow-gold hover:underline">{seat.run_name}</Link></h3>
      <p aria-live="polite" className={`mt-1 break-words ${order.status === 'cancelled' ? 'text-red-400' : seat.hold || seat.no_seat_left ? 'text-yellow-400' : 'text-gray-300'}`}>
        {howItIs(order, seat, why)}
      </p>
      <dl className="mt-3 text-sm sm:text-base">
        <Fact name="Raid">{seat.raid}</Fact>
        <Fact name="Seat">{seat.seat}{seat.item && ` with ${seat.item}`}</Fact>
        <Fact name="Starts">{formatMoment(seat.start_at)}</Fact>
        {seat.estimated_minutes != null && <Fact name="Lasts about">{formatDuration(seat.estimated_minutes)}</Fact>}
        <Fact name="Leader">{whoInvites(order, seat)}</Fact>
        {['pending', 'confirmed'].includes(order.status) && seat.run_status === 'scheduled' && <Fact name="Cancel for your gold">{untilWhen(seat)}</Fact>}
      </dl>
      {isTheirs && (
        <NotRight
          runStatus={seat.run_status} canObject={!!seat.can_object} objection={seat.objection ?? null} isPending={objects.isPending}
          error={objects.isError ? apiReason(objects.error, 'It could not be sent. Try again.') : null} onSend={(text) => objects.mutate(text)}
        />
      )}
      {isOffered && (
        <div ref={asks.place} className="mt-4 scroll-my-4">
          {!asks.isOpen ? (
            <button
              ref={asks.button} type="button" onClick={asks.open}
              className="w-full bg-red-500/20 hover:bg-red-500/30 text-red-400 border border-red-500/50 font-medium py-2 px-4 rounded transition-colors min-h-[44px]"
            >
              {cancels ? CANCEL_SEAT : CANNOT_COME}
            </button>
          ) : (
            <div ref={asks.form} role="alertdialog" tabIndex={-1} aria-label={cancels ? CANCEL_SEAT : CANNOT_COME} className="bg-red-500/10 border border-red-500/50 rounded p-4 outline-none">
              <p className="text-red-300 text-sm mb-3">
                {cancels
                  ? `Your seat will be for somebody else. ${back}`.trim()
                  : 'The limit to cancel has passed, so your gold is not given back. Its leader will know that you cannot come, and your seat stays in the run.'}
              </p>
              <div className="flex gap-3">
                <button type="button" onClick={() => change.mutate()} disabled={change.isPending} className="flex-1 bg-red-500 hover:bg-red-600 text-white font-bold py-2 px-4 rounded disabled:opacity-50 min-h-[44px]">
                  {change.isPending ? 'Saving...' : cancels ? 'Yes, cancel my seat' : "Yes, I can't come"}
                </button>
                <button type="button" onClick={asks.close} className="flex-1 bg-gray-600 hover:bg-gray-700 text-white font-medium py-2 px-4 rounded min-h-[44px]">Keep it</button>
              </div>
            </div>
          )}
        </div>
      )}
    </section>
  )
}
