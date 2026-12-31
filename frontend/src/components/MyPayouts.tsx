import { useState, type FormEvent, type ReactNode } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import type { MyPayout } from '../services/api'
import { apiReason } from '../utils/apiError'
import { formatDate, formatGold } from '../utils/format'
import { formatLocalTime } from '../utils/orderTime'
import { CODE_EXAMPLE, WRONG_AMOUNT } from '../utils/payouts'
import BlockTitle from './ui/BlockTitle'
import EmptyState from './EmptyState'
import Field from './ui/Field'
import StatusBadge from './ui/StatusBadge'

/** What a booster and an advertiser read of what they are paid: the payouts that wait, with the box for the code of one, and each one that ended. */

/** Tells the admin that the gold is not what the payout says. */
function WrongAmount({ tell }: { tell: (reason: string) => Promise<unknown> }) {
  const [isOpen, setIsOpen] = useState(false)
  const [reason, setReason] = useState('')
  const send = useMutation({ mutationFn: () => tell(reason), onSuccess: () => { setIsOpen(false); setReason('') } })

  const cancel = () => {
    setIsOpen(false)
    setReason('')
    send.reset()
  }

  if (!isOpen) return (
    <>
      <button type="button" onClick={() => setIsOpen(true)} className="min-h-[44px] text-sm text-red-400 hover:text-red-300 hover:underline">{WRONG_AMOUNT.button}</button>
      {send.isSuccess && <p role="status" className="text-xs text-green-400">{WRONG_AMOUNT.thanks}</p>}
    </>
  )
  return (
    <div className="mt-3 p-3 bg-red-500/10 border border-red-500/30 rounded-lg">
      <Field label={WRONG_AMOUNT.asks} required error={send.isError ? apiReason(send.error, 'The message was not sent') : undefined}>
        {(control) => (
          <textarea
            {...control} value={reason} placeholder={WRONG_AMOUNT.example} maxLength={500} rows={2} className="input text-sm"
            onChange={(e) => { setReason(e.target.value); if (send.isError) send.reset() }}
          />
        )}
      </Field>
      <div className="flex justify-end gap-3 mt-3">
        <button type="button" onClick={cancel} className="btn-secondary text-sm">Cancel</button>
        <button type="button" onClick={() => send.mutate()} disabled={!reason.trim() || send.isPending} className="btn-danger text-sm">{send.isPending ? 'Sending...' : 'Send'}</button>
      </div>
    </div>
  )
}

interface ActivePayoutsProps {
  payouts: MyPayout[]
  /** The states of the ones whose code can be written here. */
  takesCode: string[]
  /** Where they find it (WHERE_THE_CODE_IS). */
  whereItIs: string
  confirm: (code: string) => Promise<{ data: { amount: number } }>
  /** What is read again once one is confirmed. */
  keys: string[]
  tellWrong?: (id: string, reason: string) => Promise<unknown>
}

/** The payouts that wait: for the gold, for its code or for another code. */
export function ActivePayouts({ payouts, takesCode, whereItIs, confirm, keys, tellWrong }: ActivePayoutsProps) {
  const client = useQueryClient()
  const [code, setCode] = useState('')
  const send = useMutation({
    mutationFn: confirm,
    onSuccess: ({ data }) => {
      setCode('')
      toast.success(`Payout of ${formatGold(data.amount)} confirmed`)
      for (const key of keys) void client.invalidateQueries({ queryKey: [key] })
    },
  })
  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (code.trim()) send.mutate(code.trim())
  }

  return (
    <section aria-labelledby="active-payouts" className="card p-4 sm:p-6">
      <BlockTitle id="active-payouts">Active Payouts</BlockTitle>
      <ul className="space-y-3">
        {payouts.map((payout) => (
          <li key={payout.id} className="rounded-lg border border-midnight-purple/30 bg-midnight-deep p-4 text-sm text-gray-400">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-lg font-bold text-wow-gold">{formatGold(payout.amount)}</span>
              <StatusBadge kind="payout" status={payout.status} size="md" />
            </div>
            <p className="mt-1 break-words">
              From {payout.admin_name} · {payout.sent_at ? `Sent ${formatDate(payout.sent_at)}` : `Started ${formatDate(payout.created_at)}`}
            </p>
            {payout.status === 'expired'
              ? <p className="mt-1 text-yellow-400">{payout.sent_at && 'Its gold was sent. '}Ask an admin for a new code.</p>
              : <p className="mt-1">Expires {formatLocalTime(payout.expires_at)}</p>}
            {tellWrong && payout.status === 'awaiting_confirmation' && <WrongAmount tell={(reason) => tellWrong(payout.id, reason)} />}
          </li>
        ))}
      </ul>

      {payouts.some(({ status }) => takesCode.includes(status)) && (
        <form onSubmit={submit} className="mt-6 flex flex-col gap-3 sm:max-w-lg">
          <Field
            label="Payout Code" required hint={whereItIs}
            error={send.isError ? apiReason(send.error, 'Failed to confirm the payout') : undefined}
          >
            {(control) => (
              <input
                {...control} type="text" value={code} placeholder={CODE_EXAMPLE} autoComplete="off" className="input font-mono tracking-wider"
                onChange={(e) => { setCode(e.target.value.toUpperCase()); if (send.isError) send.reset() }}
              />
            )}
          </Field>
          <button type="submit" disabled={!code.trim() || send.isPending} className="btn-primary sm:self-end">{send.isPending ? 'Confirming...' : 'Confirm Payout'}</button>
        </form>
      )}
    </section>
  )
}

/** The date of one that ended, with what it is. Nobody writes down when one was cancelled. The API filters by the same one (my-history). */
function whenIt({ status, created_at, confirmed_at, expires_at }: MyPayout): string {
  if (status === 'confirmed') return `Confirmed ${formatDate(confirmed_at ?? created_at)}`
  return status === 'cancelled' ? `Started ${formatDate(created_at)}` : formatDate(expires_at)
}

/** A payout that ended, in a <ul>. `what`: whose gold it was, if no admin gave it: then nobody confirmed it either. */
export function PayoutRow({ payout, what }: { payout: MyPayout; what?: ReactNode }) {
  const { amount, status } = payout, isTheirs = status === 'confirmed'
  return (
    <li className="flex items-baseline justify-between gap-4 py-3 border-b border-gray-700 last:border-0">
      <div className="min-w-0 break-words">
        <span className={`font-medium ${isTheirs ? 'text-wow-gold' : 'text-gray-400'}`}>{amount < 0 ? '−' : isTheirs ? '+' : ''}{formatGold(Math.abs(amount))}</span>{' '}
        <span className="text-sm text-gray-400">{what || `from ${payout.admin_name}`}</span>
        {payout.payment_code && <div className="text-xs font-mono text-gray-400">{payout.payment_code}</div>}
      </div>
      <div className="shrink-0 text-right text-xs text-gray-400">
        {!isTheirs && <div className="mb-1"><StatusBadge kind="payout" status={status} /></div>}
        {what ? formatDate(payout.confirmed_at ?? payout.created_at) : whenIt(payout)}
      </div>
    </li>
  )
}

export const NoPayouts = () => <EmptyState variant="earnings" title="No Payouts Yet" description="The payouts that you confirm are here." />
