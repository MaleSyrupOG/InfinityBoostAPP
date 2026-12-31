import { useEffect, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { CheckCircle, Copy, RotateCcw } from 'lucide-react'
import { ordersApi, type Refund, type Order } from '../services/api/orders'
import { formatLocalTime } from '../utils/orderTime'
import { formatGold } from '../utils/format'
import { ADVERTISER_KEYS, isWhole } from '../utils/handOver'
import { apiReason } from '../utils/apiError'
import { RefundBadge } from './ui/StatusBadge'

export { RefundBadge }  // where the lists of orders look for it

type Props = {
  order: Order
  admin?: boolean
  onConfirmed?: (refund: Refund) => void
}

export default function OrderRefund({ order, admin, onConfirmed }: Props) {
  const queryClient = useQueryClient()
  const [accepted, setAccepted] = useState(false)
  const [busy, setBusy] = useState(false)
  const [code, setCode] = useState('')
  const [issued, setIssued] = useState<{ refund: Refund; code: string }>()
  const [wasRead, setWasRead] = useState(false)
  const [error, setError] = useState('')
  const [copied, setCopied] = useState(false)
  const refund = order.refund
  // The order knows of the code that was made here. From then on, a pending refund is another one: more gold arrived.
  const isKnown = !!issued && !!refund && (refund.status === 'refunded' || issued.refund.expires_at === refund.expires_at)
  useEffect(() => {
    if (isKnown) setWasRead(true)
  }, [isKnown])
  const who = order.collected_by
  if (admin && order.status === 'cancelled' && who && who.has > 0) {
    return (
      <p className="rounded-lg border border-wow-gold/30 bg-wow-gold/5 p-4 text-sm text-gray-300 break-words">
        {who.name} still has {formatGold(who.has)} of the customer. Write it down when they hand it over: then all of it is given back at once.
      </p>
    )
  }
  // A part of a seat goes back too, once its raid run is closed
  if (!refund || order.status !== 'cancelled' && !order.seat) return null

  const done = refund.status === 'refunded'
  const expired = refund.status === 'expired'
  const reissue = refund.status !== 'pending'
  const isPart = order.status !== 'cancelled'
  // For its customer it is one line. A seat that gave a part back says it with how its run went, and not gold that had come twice
  if (done && onConfirmed && order.seat?.returned) return null
  // There before it says something, or it is not read aloud when they confirm it
  const isBack = onConfirmed && (
    <p role="status" className="text-sm sm:text-base text-gray-300">
      {done && <>You got {formatGold(refund.amount)} back{refund.confirmed_at && <> on <time dateTime={refund.confirmed_at + 'Z'}>{formatLocalTime(refund.confirmed_at)}</time></>}.</>}
    </p>
  )
  if (done && isBack) return isBack
  const amount = formatGold(refund.amount)
  const allowConfirm = !admin && onConfirmed && refund.status === 'awaiting_confirmation'
  const currentCode = issued && !done && !expired &&
    (refund.status === 'pending' ? !wasRead : issued.refund.expires_at === refund.expires_at) ? issued : undefined

  async function submit() {
    if (!refund || busy || !accepted) return
    setBusy(true)
    setError('')
    try {
      if (admin) {
        const { data } = await ordersApi.sendRefund(order.id, refund.amount, reissue)
        setIssued(data)
        setWasRead(false)
        setCopied(false)
      } else if (allowConfirm && code.trim()) {
        const { data } = await ordersApi.confirmRefund(order.id, code.trim())
        onConfirmed?.(data)
        setCode('')
      }
      setAccepted(false)
    } catch (err) {
      setError(apiReason(err, 'Could not verify the refund. Refresh before trying again.'))
    } finally {
      setBusy(false)
      for (const key of ['admin-orders', 'order', 'my-orders', 'admin-transactions', 'admin-transaction-stats', 'order-lookup']) {
        queryClient.invalidateQueries({ queryKey: [key] })
      }
      for (const queryKey of ADVERTISER_KEYS) queryClient.invalidateQueries({ queryKey })
    }
  }

  return <>
    {isBack}
    <section aria-label="Order refund" className={`rounded-lg border p-4 space-y-3 text-sm ${done
      ? 'border-emerald-500/30 bg-emerald-500/5' : 'border-wow-gold/30 bg-wow-gold/5'}`}>
      <div className="flex items-center justify-between flex-wrap gap-2">
        <div className="flex items-center gap-2">
          {done ? <CheckCircle size={16} className="text-emerald-400" /> : <RotateCcw size={16} className="text-wow-gold" />}
          {/* What a dispute, and a refusal of the API, call it */}
          {admin && <h3 className="text-base font-bold">Refund</h3>}
          {/* The box is of the gold that went back */}
          <RefundBadge order={{ status: order.status, refund: currentCode?.refund ?? refund }} />
        </div>
        <strong className="ml-auto text-base text-wow-gold tabular-nums">{amount}</strong>
      </div>
      {done ? (
        <p className="text-emerald-200">Receipt confirmed{refund.confirmed_at && ' · ' + formatLocalTime(refund.confirmed_at)}</p>
      ) : currentCode ? (
        <div className="space-y-2" role="status">
          <p>Share this one-time code privately with the customer. It is only shown here once.</p>
          <div className="flex items-center justify-between gap-2 rounded bg-black/30 p-3">
            <code className="font-bold text-base break-all select-all">{currentCode.code}</code>
            <button type="button" aria-label="Copy refund code" className="text-wow-gold p-1" onClick={async () => {
              try {
                await navigator.clipboard.writeText(currentCode.code)
                setCopied(true)
              } catch { setError('Select the code and copy it manually.') }
            }}>{copied ? 'Copied' : <Copy size={18} />}</button>
          </div>
          {currentCode.refund.expires_at && <p className="text-xs text-gray-400">Expires {formatLocalTime(currentCode.refund.expires_at)}</p>}
        </div>
      ) : admin ? (
        <>
          {isPart && order.seat?.return_why && <p className="text-gray-300 break-words">It is a part of this seat. {order.seat.return_why}.</p>}
          <p className="text-gray-300">{reissue
            ? 'The return was already recorded. Replace the code only if needed. Do not send gold again.'
            : 'Return the gold in-game before generating a code. This button only records the return.'}</p>
          {!!order.hand_over?.kept && (
            <p className="text-amber-300 break-words">
              {who?.name ?? 'Its advertiser'} kept {formatGold(order.hand_over.kept)} of it, and the customer gets all of it back.
              {isWhole(order.hand_over) && order.hand_over.owes > 0 && ` They owe ${formatGold(order.hand_over.owes)} now in all.`}
            </p>
          )}
          {refund.expires_at && <p className="text-xs text-gray-400">Code expiry · {formatLocalTime(refund.expires_at)}</p>}
          <label className="flex items-start gap-2">
            <input className="mt-1 accent-wow-gold" type="checkbox" checked={accepted} onChange={e => setAccepted(e.target.checked)} />
            {reissue ? 'Invalidate the previous code' : `I returned ${amount} for ${order.order_number}`}
          </label>
          <button type="button" className="btn-primary w-full disabled:opacity-50" onClick={submit} disabled={!accepted || busy}>
            {busy ? 'Saving…' : reissue ? 'Replace code' : 'Generate refund code'}
          </button>
        </>
      ) : allowConfirm ? (
        <>
          <p className="text-gray-300">Only confirm once you have received the gold. Use the private code here or in Discord under /my-status.</p>
          <label className="block">Refund code
            <input className="input w-full mt-1 font-mono" autoComplete="off" maxLength={64} placeholder="REF-…" value={code}
              onChange={e => setCode(e.target.value.toUpperCase())} />
          </label>
          <label className="flex items-start gap-2">
            <input className="mt-1 accent-wow-gold" type="checkbox" checked={accepted} onChange={e => setAccepted(e.target.checked)} />
            I received {amount} for {order.order_number}
          </label>
          <button type="button" className="btn-primary w-full disabled:opacity-50" onClick={submit} disabled={!accepted || !code.trim() || busy}>
            {busy ? 'Confirming…' : 'Confirm refund'}
          </button>
        </>
      ) : (
        <p className="text-gray-300">{expired ? 'Ask the administrator for a replacement code.' : 'Waiting for the in-game refund and receipt code.'}</p>
      )}
      {!done && error && <p role="alert" className="text-red-400">{error}</p>}
    </section>
  </>
}
