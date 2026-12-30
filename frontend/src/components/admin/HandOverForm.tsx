import { useEffect, useId, useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { adminApi, ordersApi, type Order } from '../../services/api'
import { apiReason } from '../../utils/apiError'
import { isBundleOrder } from '../../utils/bundle'
import { formatGold } from '../../utils/format'
import { isWhole, refreshHandOvers } from '../../utils/handOver'
import { canChangeTeam } from '../../utils/orderBoosters'
import GoldCode, { NO_CODE, cameWith, saysCode } from './GoldCode'

type Giver = 'customer' | 'advertiser'

interface HandOverFormProps {
  order: Order
  title?: string
  onDone: () => void
  onCancel: () => void
}

/** Gold that arrives for an order that its advertiser collects, or did. Who gave it changes everything: 80,000g of the advertiser is
 *  the whole order less their commission, and of the customer it is a part. So nothing is chosen, and how much arrived is empty. */
export default function HandOverForm({ order: listed, title = 'Record Payment', onDone, onCancel }: HandOverFormProps) {
  const queryClient = useQueryClient()
  // The lists only say how it stands
  const { data } = useQuery({
    queryKey: ['order', listed.id], queryFn: () => ordersApi.get(listed.id), enabled: !isWhole(listed.hand_over),
  })
  const order: Order = isWhole(listed.hand_over) ? listed : data?.data ?? listed
  const gold = isWhole(order.hand_over) ? order.hand_over : null
  const advertiser = order.collected_by?.name ?? 'The advertiser', customer = gold?.customer ?? order.customer_discord_username ?? 'The customer'
  const isComplete = gold?.state === 'arrived'

  const [giver, setGiver] = useState<Giver | null>(null)
  const [amount, setAmount] = useState('')
  const [character, setCharacter] = useState('')
  const [realm, setRealm] = useState('')
  const [method, setMethod] = useState<'trade' | 'mail'>('trade')
  const [code, setCode] = useState(NO_CODE)
  // What the admin saw when they wrote it: the API refuses it if somebody has written down more since
  const [before, setBefore] = useState(listed.gold_paid)
  const id = useId()
  const to = gold?.to
  useEffect(() => {
    if (!to) return
    setCharacter((written) => written || to.character)
    setRealm((written) => written || to.realm)
  }, [to?.character, to?.realm]) // eslint-disable-line react-hooks/exhaustive-deps

  const save = useMutation({
    mutationFn: () => adminApi.recordPayment({
      order_id: order.id, gold_amount: parseInt(amount), character_received: character.trim(), realm_received: realm.trim(),
      payment_method: method, given_by: giver!, arrived_before: before, ...cameWith(code),
    }),
    onSuccess: onDone,
    onSettled: () => refreshHandOvers(queryClient),
  })

  // It was refused because of that, and what there is now is here. What they had written can be the same gold: they write it again
  useEffect(() => {
    if (!save.isError || order.gold_paid === before) return
    setBefore(order.gold_paid)
    setAmount('')
    setGiver(null)
  }, [save.isError, order.gold_paid]) // eslint-disable-line react-hooks/exhaustive-deps

  const boosters = order.required_boosters
  const says = !gold ? null : isComplete
    ? `An admin has all the gold that ${advertiser} had to hand over. What comes now is of ${customer}.`
    : gold.is_cancelled
      ? `${advertiser} hands over all ${formatGold(gold.price)}.${gold.commission ? ` If they keep ${formatGold(gold.commission)}, they owe them.` : ''}`
      : `${customer} pays ${formatGold(gold.price)}. ${advertiser} keeps ${formatGold(gold.keep)} and hands over ${formatGold(gold.price - gold.keep)}. `
        + 'If less arrives, the order goes on waiting for the rest.'

  return (
    <form
      aria-label={title}
      className="border border-gray-700 rounded-lg p-4 space-y-4 text-sm break-words"
      onSubmit={(event: FormEvent) => {
        event.preventDefault()
        save.mutate()
      }}
    >
      <h3 className="text-sm font-semibold text-gray-400 uppercase tracking-wider">{title}</h3>
      {says && <p className="text-gray-300">{says}</p>}
      {/* The services of the catalogue say how many it needs, and here nobody has */}
      {!order.service_id && !isBundleOrder(order) && order.status === 'pending' && canChangeTeam(order) && (
        <p className="text-gray-300">
          It has no service: when it is paid its roll opens at once, for {boosters} booster{boosters > 1 ? 's' : ''}. If that is wrong, change
          Boosters Needed in its page first.
        </p>
      )}
      <fieldset>
        <legend className="text-xs text-gray-400 mb-1">Who gave you this gold?</legend>
        <div className="flex flex-wrap gap-x-6 gap-y-2">
          {([['advertiser', advertiser, 'its advertiser'], ['customer', customer, 'its customer']] as const).map(([value, name, what]) => (
            <label key={value} className={`flex items-center gap-2 min-w-0 ${isComplete && value === 'advertiser' ? 'opacity-50' : ''}`}>
              <input
                type="radio" name={`${id}-giver`} className="accent-wow-gold" checked={giver === value} required
                disabled={isComplete && value === 'advertiser'} onChange={() => setGiver(value)}
              />
              <span className="min-w-0"><span className="text-white">{name}</span>, {what}</span>
            </label>
          ))}
        </div>
      </fieldset>
      {giver === 'customer' && !isComplete && (
        <p className="text-yellow-400">
          {advertiser} does not collect this order any more: what is left is paid to you, and their commission is paid when it is completed.
        </p>
      )}
      <div>
        <label htmlFor={`${id}-amount`} className="block text-xs text-gray-400 mb-1">Gold that arrived</label>
        <input id={`${id}-amount`} type="number" min={1} required className="input w-full" value={amount} onChange={(e) => setAmount(e.target.value)} />
        {gold && !isComplete && gold.left > 0 && giver !== 'customer' && (
          <p className="text-xs text-gray-400 mt-1">{formatGold(gold.left)} has to come from {advertiser}. Write what you have in the game.</p>
        )}
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <div>
          <label htmlFor={`${id}-character`} className="block text-xs text-gray-400 mb-1">Character that received it</label>
          <input id={`${id}-character`} required maxLength={50} className="input w-full" value={character} onChange={(e) => setCharacter(e.target.value)} />
        </div>
        <div>
          <label htmlFor={`${id}-realm`} className="block text-xs text-gray-400 mb-1">Its realm</label>
          <input id={`${id}-realm`} required maxLength={100} className="input w-full" value={realm} onChange={(e) => setRealm(e.target.value)} />
        </div>
        <div>
          <label htmlFor={`${id}-method`} className="block text-xs text-gray-400 mb-1">How it came</label>
          <select id={`${id}-method`} className="input w-full" value={method} onChange={(e) => setMethod(e.target.value as 'trade' | 'mail')}>
            <option value="trade">Trade</option>
            <option value="mail">Mail</option>
          </select>
        </div>
      </div>
      <GoldCode order={order} value={code} onChange={setCode} />
      {save.isError && <p role="alert" className="text-red-400">{apiReason(save.error, 'The gold could not be written down. Try again.')}</p>}
      <div className="flex gap-2">
        <button type="button" onClick={onCancel} className="btn-secondary flex-1">Cancel</button>
        <button type="submit" disabled={save.isPending || !giver || !saysCode(code)} className="btn-primary flex-1 disabled:opacity-50">
          {save.isPending ? 'Saving…' : 'Write It Down'}
        </button>
      </div>
    </form>
  )
}
