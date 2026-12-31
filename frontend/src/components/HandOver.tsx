import { useState, type ReactNode } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { addonApi, ordersApi, type HandOver as Gold, type Order } from '../services/api'
import GoldByMail from './addon/GoldByMail'
import { apiReason } from '../utils/apiError'
import { formatGold, receiverName } from '../utils/format'
import { characterName, debtText, refreshHandOvers } from '../utils/handOver'
import { formatLocalTime } from '../utils/orderTime'

const When = ({ at }: { at?: string | null }) => (at ? <time dateTime={at + 'Z'}>{formatLocalTime(at)}</time> : null)
const Code = ({ gold }: { gold: Gold }) => <span className="font-mono text-wow-gold">{gold.code}</span>

/** To whom the gold goes. While nobody receives it there, an admin says it. */
function ToWhom({ gold }: { gold: Gold }) {
  return gold.to ? (
    <p>
      Trade it to <strong className="text-white">{receiverName(gold.to)}</strong> and whisper the code <Code gold={gold} />, or mail it with the
      code as the subject, or let the addon do it.
    </p>
  ) : <p>An admin will tell you which character receives it.</p>
}

function ToHandOver({ gold }: { gold: Gold }) {
  const left = formatGold(gold.left)
  return (
    <>
      {gold.is_cancelled && <p>This order was cancelled, so its customer gets everything back.</p>}
      {gold.arrived > 0 && <p>An admin has {formatGold(gold.arrived)}. {left} is left to hand over.</p>}
      <p>
        <strong className="text-white">Hand over {gold.is_cancelled && !gold.arrived ? 'all ' : ''}{left}{!gold.is_late && <> before <When at={gold.before} /></>}.</strong>
      </p>
      {gold.is_late && (
        <p className="text-red-400">
          It was due on <When at={gold.before} />. Hand it over now: you can collect other orders again when an admin writes it down.
        </p>
      )}
      <ToWhom gold={gold} />
      {gold.is_cancelled && gold.commission > 0 && (
        <p>If you keep your {formatGold(gold.commission)}, you owe them, and they come off your next commissions.</p>
      )}
      {!gold.is_cancelled && gold.keep > 0 && <p>You keep {formatGold(gold.keep)}: it is your commission.</p>}
      {gold.only_customer_says && (
        <p className="text-yellow-300">
          {gold.customer} says that they paid you. If they did not, tell an admin with /ticket before <When at={gold.before} />.
        </p>
      )}
    </>
  )
}

function Arrived({ gold }: { gold: Gold }) {
  if (gold.is_cancelled) {
    return (
      <p>
        This order was cancelled, and its customer gets everything back.
        {gold.kept > 0 && ` The ${formatGold(gold.kept)} that you kept count as gold that was already paid to you.`}
      </p>
    )
  }
  const what = !gold.kept ? `Your commission of ${formatGold(gold.keep)} is paid to you when the order is completed.`
    : gold.kept >= gold.keep ? `Your commission of ${formatGold(gold.keep)} is paid: you kept it.`
      : `You kept ${formatGold(gold.kept)} of your commission, and the other ${formatGold(gold.keep - gold.kept)} is paid to you when the order is completed.`
  return <p>An admin has the {formatGold(gold.arrived)}. {what}</p>
}

const TEXTS: Record<Gold['state'], (gold: Gold) => ReactNode> = {
  to_collect: (gold) => (
    <>
      <p>
        Collect <strong className="text-wow-gold">{formatGold(gold.price)}</strong> from {gold.customer}
        {gold.collect_with && <> with <strong className="text-white">{receiverName(gold.collect_with)}</strong></>}. They whisper you the code{' '}
        <Code gold={gold} />.
      </p>
      <p>You keep {formatGold(gold.keep)} ({gold.rate_display}) and hand over {formatGold(gold.left)} to an admin. The order starts then.</p>
    </>
  ),
  to_hand_over: (gold) => <ToHandOver gold={gold} />,
  handed_over: (gold) => (
    <>
      <p>You said that you handed it over. An admin is checking it.</p>
      {gold.is_late && <p>You said it when its day had passed, so you can collect other orders again when an admin writes it down.</p>}
      {gold.is_cancelled && gold.commission > 0 && (
        <p>
          The order was cancelled, so there is no commission. If you kept your {formatGold(gold.commission)}, hand them over too, or you owe them
          and they come off your next commissions.
        </p>
      )}
    </>
  ),
  arrived: (gold) => <Arrived gold={gold} />,
  closed: () => <p>This order was cancelled. Do not take its gold.</p>,
  moved: () => <p>An admin collects this order now. Do not take its gold. Your commission is paid to you when it is completed.</p>,
}

/** The gold of an order, for the advertiser who collects it: how much, with which character, to whom it goes and until when. */
export default function HandOver({ order, gold, onChange }: { order: Order; gold: Gold; onChange: (order: Order) => void }) {
  const queryClient = useQueryClient()
  // The question that they are reading. The page reads the order again by itself: a Yes to another one is never sent
  const [asked, setAsked] = useState<string | null>(null)
  const collects = gold.state === 'to_collect' || gold.can_say_paid
  const say = useMutation({
    mutationFn: () => collects ? ordersApi.submitPayment(order.id, true) : ordersApi.handedOver(order.id),
    onSuccess: ({ data }) => {
      setAsked(null)
      onChange(data)
      refreshHandOvers(queryClient)
    },
  })
  const button = collects ? 'I Have the Gold' : gold.state === 'to_hand_over' ? 'I Handed It Over' : null
  const question = collects
    ? `Has ${gold.customer} given you the ${formatGold(gold.price)}? They hear that you have it, and you have 24 hours to hand it over.`
    : `Have you traded or mailed the ${formatGold(gold.left)}${gold.to ? ` to ${characterName(gold.to)}` : ''}? The admins look for it now.`
  const isAsking = asked === question

  return (
    <section aria-label="The gold of this order" className="bg-wow-gold/5 border border-wow-gold/30 rounded p-4 mb-4 space-y-2 text-sm text-gray-300 break-words">
      <h4 className="text-wow-gold font-bold">The Gold of This Order</h4>
      {TEXTS[gold.state](gold)}
      {gold.owes > 0 && <p className="text-red-400">{debtText(gold.owes, gold.pay_back_to)}</p>}
      {(gold.state === 'to_hand_over' || gold.state === 'handed_over') && (
        <GoldByMail
          load={() => addonApi.handOvers(order.order_number)} canCopy={gold.state === 'to_hand_over'}
          onSaid={() => { refreshHandOvers(queryClient); queryClient.invalidateQueries({ queryKey: ['order-lookup'] }) }}
        />
      )}
      {say.isError && <p role="alert" className="text-red-400">{apiReason(say.error, 'It could not be saved. Try again.')}</p>}
      {button && !isAsking && (
        <button
          type="button"
          onClick={() => { say.reset(); setAsked(question) }}
          className="w-full bg-wow-gold hover:bg-wow-gold/80 text-black font-bold py-2 px-4 rounded transition-colors min-h-[44px]"
        >
          {button}
        </button>
      )}
      {button && isAsking && (
        <div role="alertdialog" aria-label={button} className="bg-yellow-500/10 border border-yellow-500/50 rounded p-3 space-y-3">
          <p className="text-yellow-300">{question}</p>
          <div className="flex gap-3">
            <button
              type="button"
              onClick={() => say.mutate()}
              disabled={say.isPending}
              className="flex-1 bg-wow-gold hover:bg-wow-gold/80 text-black font-bold py-2 px-4 rounded transition-colors disabled:opacity-50 min-h-[44px]"
            >
              {say.isPending ? 'Saving...' : 'Yes'}
            </button>
            <button
              type="button"
              onClick={() => { say.reset(); setAsked(null) }}
              className="flex-1 bg-gray-600 hover:bg-gray-700 text-white font-medium py-2 px-4 rounded transition-colors min-h-[44px]"
            >
              Not Yet
            </button>
          </div>
        </div>
      )}
    </section>
  )
}
