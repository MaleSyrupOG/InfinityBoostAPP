import { useEffect, useId, useState, type FormEvent, type Ref } from 'react'
import { useNavigate } from 'react-router'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { AxiosError } from 'axios'
import { toast } from 'sonner'
import { customerApi, seatsApi, type RaidRun, type SavedCharacter, type SeatData } from '../../services/api'
import { QUERY_KEYS } from '../../constants/queryKeys'
import { useClasses } from '../../hooks/useClasses'
import { useOrderId } from '../../hooks/useOrderId'
import { clearStoredReferralCode, getStoredReferralCode } from '../../hooks/useReferral'
import { apiReason } from '../../utils/apiError'
import { BALANCE_KEYS } from '../../utils/balance'
import { formatGold } from '../../utils/format'
import { BEFORE_A_SEAT, onlyFaction, WHO_GETS_WHAT } from '../../utils/status'
import { nameOfKey } from '../../utils/wow-constants'

const EMPTY = { character_name: '', character_realm: '', character_class: '', faction: '' }

function Line({ name, children, isTotal = false }: { name: string; children: string; isTotal?: boolean }) {
  return (
    <div className={`flex justify-between gap-3 ${isTotal ? 'font-bold border-t border-gray-700 pt-2' : ''}`}>
      <dt className={isTotal ? '' : 'text-gray-400'}>{name}</dt>
      <dd className={`text-right break-words min-w-0 ${isTotal ? 'text-wow-gold' : ''}`}>{children}</dd>
    </div>
  )
}

/** A customer chooses their seat, reads what it costs and orders it. It is theirs when its payment is confirmed: the page of the order says
 *  how to pay it. Discord asks for the same (bot/seat_buttons.py). */
export default function BuySeat({ run, ref, onCancel }: { run: RaidRun; ref: Ref<HTMLFormElement>; onCancel: () => void }) {
  const id = useId(), navigate = useNavigate(), client = useQueryClient()
  const seats = run.sells.filter((sold) => sold.kind === 'seat'), items = run.sells.filter((sold) => sold.kind === 'item')
  const [choice, setChoice] = useState({
    price_id: seats.find((sold) => sold.left > 0)?.id ?? '', item_id: '', use_affiliate_balance: false, use_loyalty_balance: false,
  })
  const [who, setWho] = useState(EMPTY)
  const classes = useClasses().filter((one) => !run.armor || one.armor === run.armor)

  const { data: saved } = useQuery({ queryKey: ['saved-characters'], queryFn: () => customerApi.getCharacters() })
  // In a run of only one faction there is nothing to choose
  const isOfOne = !!onlyFaction(run), faction = isOfOne ? run.faction! : who.faction, howTheyGetIn = run.gets_in?.[faction]
  if (isOfOne && who.faction && who.faction !== faction) setWho(EMPTY) // it changed while they wrote: that character does not go as if it played this one
  const characters: SavedCharacter[] = ((saved?.data ?? []) as SavedCharacter[]).filter((one) => one.region === run.region && (!isOfOne || one.faction === faction))

  const chosen = { ...choice, item_id: choice.item_id || null }
  const priced = useQuery({
    queryKey: ['seat-price', run.number, chosen],
    queryFn: () => seatsApi.price(run.number, chosen),
    placeholderData: keepPreviousData, gcTime: 0, retry: false, enabled: !!chosen.price_id,
  })
  const price = priced.error ? undefined : priced.data?.data
  // What was chosen can be sold out while they write
  useEffect(() => {
    if ((priced.error as AxiosError | null)?.response?.status === 409) void client.invalidateQueries({ queryKey: QUERY_KEYS.raidRun(String(run.number)) })
  }, [priced.error, client, run.number])

  // The code of a link that brought them. They did not write it, so one that they cannot use is left out and does not stop their order.
  // Asked once: if the answer to an order is lost, that order has used it up, and it has to be sent again as it was
  const [code, setCode] = useState(getStoredReferralCode)
  const checked = useQuery({
    queryKey: ['order-code', code], queryFn: () => customerApi.checkOrderCode(code!), enabled: !!code, retry: false, gcTime: 0, staleTime: Infinity,
  })
  const isRefused = (checked.error as AxiosError | null)?.response?.status === 400
  useEffect(() => {
    if (!isRefused) return
    clearStoredReferralCode()
    setCode(null)
  }, [isRefused])

  const askFor = useOrderId(`raid-seat:${run.number}`)
  const buy = useMutation({
    mutationFn: (data: SeatData) => askFor(data, (order_id) => seatsApi.buy(run.number, { ...data, order_id })),
    onSuccess: ({ data }, sent) => {
      if (sent.referral_code) clearStoredReferralCode()
      for (const queryKey of [['orders'], ['customer-orders'], ['my-orders'], ...BALANCE_KEYS, QUERY_KEYS.raidSeat(String(run.number)), QUERY_KEYS.raidRun(String(run.number)), QUERY_KEYS.raidRuns()]) {
        void client.invalidateQueries({ queryKey })
      }
      toast.success(data.status === 'confirmed' ? 'Your seat is reserved' : `Order ${data.order_number} created`, {
        description: data.status === 'confirmed' ? undefined : 'Its page says how to pay it.',
      })
      navigate(`/lookup?order=${data.order_number}`)
    },
    onError: (error: AxiosError) => {
      if (error.response?.status !== 409) return
      // Something that they read is not true any more: the price, their balance or what is left
      void priced.refetch()
      for (const queryKey of [...BALANCE_KEYS, QUERY_KEYS.raidRun(String(run.number)), QUERY_KEYS.raidSeat(String(run.number))]) void client.invalidateQueries({ queryKey })
    },
  })

  const isChecking = priced.isFetching || checked.isLoading
  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (!price || isChecking) return
    buy.mutate({
      ...chosen, ...who, faction, character_name: who.character_name.trim(), character_realm: who.character_realm.trim(),
      expected_price: price.price, expected_to_pay: price.to_pay, referral_code: code ?? undefined,
    })
  }
  const pick = (characterId: string) => {
    const one = characters.find((character) => character.id === characterId)
    if (!one) return
    const plays = classes.some(({ key }) => key === one.character_class) ? one.character_class! : ''
    setWho({ character_name: one.name, character_realm: one.realm, character_class: plays, faction: one.faction })
  }
  const balances = [
    ['use_affiliate_balance', 'affiliate balance', price?.affiliate_balance], ['use_loyalty_balance', 'milestone balance', price?.loyalty_balance],
  ] as const
  const input = 'input min-h-[44px]'

  return (
    <form ref={ref} aria-label="Buy a seat" onSubmit={submit} className="card p-4 sm:p-6 space-y-5">
      <h2 className="font-bold text-lg">Buy a seat</h2>

      <fieldset className="space-y-2">
        <legend className="text-sm mb-1">Type of seat</legend>
        {seats.map((sold) => (
          <label key={sold.id} className={`flex items-start gap-3 bg-gray-800/50 rounded-lg p-3 min-h-[44px] ${sold.left ? '' : 'opacity-50'}`}>
            <input
              type="radio" name={`${id}-seat`} className="mt-1 accent-wow-gold" checked={choice.price_id === sold.id} disabled={!sold.left}
              onChange={() => setChoice({ ...choice, price_id: sold.id })}
            />
            <span className="min-w-0 flex-1 break-words">
              <span className="font-semibold">{sold.name}</span> · <span className="text-wow-gold">{formatGold(sold.price)}</span>
              {!sold.left && <span className="text-red-400"> · Sold out</span>}
              {sold.description && <span className="block text-sm text-gray-400 whitespace-pre-line">{sold.description}</span>}
            </span>
          </label>
        ))}
      </fieldset>
      {items.length > 0 && (
        <div>
          <label htmlFor={`${id}-item`} className="block text-sm mb-1">An item on top of it, if you want one</label>
          <select id={`${id}-item`} className="select w-full min-h-[44px]" value={choice.item_id} onChange={(e) => setChoice({ ...choice, item_id: e.target.value })}>
            <option value="">No item, only the seat</option>
            {items.map((sold) => (
              <option key={sold.id} value={sold.id} disabled={!sold.left}>{sold.name} · + {formatGold(sold.price)}{!sold.left ? ' · Sold out' : ''}</option>
            ))}
          </select>
        </div>
      )}

      <div className="space-y-3">
        {characters.length > 0 && (
          <div>
            <label htmlFor={`${id}-saved`} className="block text-sm mb-1">One of your characters</label>
            <select id={`${id}-saved`} className="select w-full min-h-[44px]" defaultValue="" onChange={(e) => pick(e.target.value)}>
              <option value="">Write another one</option>
              {characters.map((one) => <option key={one.id} value={one.id}>{one.name}-{one.realm}</option>)}
            </select>
          </div>
        )}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div className="min-w-0">
            <label htmlFor={`${id}-name`} className="block text-sm mb-1">Character</label>
            <input id={`${id}-name`} className={input} value={who.character_name} onChange={(e) => setWho({ ...who, character_name: e.target.value })} minLength={2} maxLength={50} required />
          </div>
          <div className="min-w-0">
            <label htmlFor={`${id}-realm`} className="block text-sm mb-1">Realm</label>
            <input id={`${id}-realm`} className={input} value={who.character_realm} onChange={(e) => setWho({ ...who, character_realm: e.target.value })} minLength={2} maxLength={50} required />
          </div>
          <div className="min-w-0">
            <label htmlFor={`${id}-class`} className="block text-sm mb-1">Class</label>
            <select id={`${id}-class`} className="select w-full min-h-[44px]" value={who.character_class} onChange={(e) => setWho({ ...who, character_class: e.target.value })} required>
              <option value="">Choose your class</option>
              {classes.map(({ key, name }) => <option key={key} value={key}>{name}</option>)}
            </select>
            {run.armor && <p className="text-xs text-gray-400 mt-1">This run is for the classes that wear {run.armor}.</p>}
          </div>
          {!isOfOne && (
            <div className="min-w-0">
              <label htmlFor={`${id}-faction`} className="block text-sm mb-1">Faction</label>
              <select id={`${id}-faction`} className="select w-full min-h-[44px]" value={who.faction} onChange={(e) => setWho({ ...who, faction: e.target.value })} required>
                <option value="">Choose your faction</option>
                <option value="alliance">Alliance</option>
                <option value="horde">Horde</option>
              </select>
            </div>
          )}
        </div>
        {isOfOne && <p className="text-sm text-gray-400">This run is only for the {nameOfKey(faction)}.</p>}
        <div role="status">{howTheyGetIn && <p className="text-sm text-yellow-400">{howTheyGetIn}</p>}</div>
      </div>

      {balances.map(([name, label, has]) => !!has && (
        <label key={name} className="flex items-center gap-3 min-h-[44px] text-sm">
          <input type="checkbox" className="accent-wow-gold" checked={choice[name]} onChange={(e) => setChoice({ ...choice, [name]: e.target.checked })} />
          Use my {label} ({formatGold(has)})
        </label>
      ))}

      {price && (
        <dl aria-label="Price" aria-busy={priced.isFetching} className="bg-midnight-deep rounded-lg p-3 space-y-2 text-sm">
          <Line name="Seat">{formatGold(price.seat)}</Line>
          {price.item > 0 && <Line name="Item">{`+ ${formatGold(price.item)}`}</Line>}
          {price.loyalty_discount_display && <Line name="Loyalty discount">{price.loyalty_discount_display}</Line>}
          {price.affiliate_balance_used > 0 && <Line name="Affiliate balance">{`− ${formatGold(price.affiliate_balance_used)}`}</Line>}
          {price.loyalty_balance_used > 0 && <Line name="Milestone balance">{`− ${formatGold(price.loyalty_balance_used)}`}</Line>}
          <Line name="Gold to pay" isTotal>{formatGold(price.to_pay)}</Line>
        </dl>
      )}

      {code && checked.data && <p className="text-sm text-green-400">{checked.data.data.message}</p>}

      <section aria-label="Before you pay" className="text-sm text-gray-300 space-y-2">
        <h3 className="font-semibold">Before you pay</h3>
        <p>{WHO_GETS_WHAT}</p>
        <ul className="list-disc pl-5 space-y-1">{BEFORE_A_SEAT.map((line) => <li key={line}>{line}</li>)}</ul>
        <p>The seat is yours when an admin confirms its payment. If somebody pays for the last one before you, you get all your gold back.</p>
      </section>

      {(buy.error ?? priced.error) && <p role="alert" className="text-sm text-red-400">{apiReason(buy.error ?? priced.error, 'It could not be ordered. Try again.')}</p>}
      <div className="flex flex-col-reverse sm:flex-row gap-3">
        <button type="button" onClick={onCancel} className="btn-secondary sm:flex-1 min-h-[44px]">Not now</button>
        <button type="submit" disabled={!price || isChecking || buy.isPending} className="btn-primary sm:flex-1 min-h-[44px] disabled:opacity-50">
          {buy.isPending ? 'Ordering...' : price ? `Order for ${formatGold(price.to_pay)}` : 'Order'}
        </button>
      </div>
    </form>
  )
}
