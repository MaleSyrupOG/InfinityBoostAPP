import { useState, type ReactNode } from 'react'
import { useMutation } from '@tanstack/react-query'
import { Check, Copy, Eye } from 'lucide-react'
import { ConfirmAction, DetailRow, SlidePanel, useToast } from '../../../components/admin/shared'
import StatusBadge from '../../../components/ui/StatusBadge'
import { useAuth } from '../../../context/AuthContext'
import { advertiserPaymentsApi, boosterPaymentsApi } from '../../../services/api'
import { apiReason } from '../../../utils/apiError'
import { copy } from '../../../utils/copy'
import { formatDateTime, formatGold } from '../../../utils/format'
import { ANOTHER_ADMIN_PAYS, paysThemselves } from '../../../utils/permissions'
import { LifecycleStep } from './BoosterPaysHelpers'

/** A payout, whoever gets it. */
export interface ShownPayout {
  id: string
  payee: { id: string; name: string }
  admin_id: string
  admin_name: string
  amount: number
  status: string
  created_at: string
  sent_at: string | null
  confirmed_at: string | null
  /** What a booster says that they got, when it is not this amount. */
  wrong_amount?: string | null
  /** What it pays, or what it was if nobody sent it. */
  what?: [name: string, value: ReactNode]
  /** Written down at once, and not sent by anybody: it has no steps. */
  isWrittenDown?: boolean
}

/** The code of a payout, which only who started it can see. */
export interface PayoutCode { id: string; code: string }

type Act = 'send' | 'cancel' | 'renew'
const FAILED: Record<Act | 'look', string> = {
  send: 'Failed to mark it as sent', cancel: 'Failed to cancel the payout', renew: 'Failed to renew the code', look: 'Failed to get the code',
}

/** What comes next, for the admin who looks at it. */
function whatIsNext(kind: PayoutPanelProps['kind'], { status, sent_at, admin_id, admin_name }: ShownPayout, me?: string): [says: string, color: string] {
  switch (status) {
    case 'pending': return [`Give the gold in the game once, and then mark it as sent. ${kind === 'booster' ? 'They confirm it with the code.'
      : 'Give them the code: they confirm it in Payouts, in their Advertiser Dashboard.'}`, 'text-yellow-400']
    case 'awaiting_confirmation': return ['The gold is marked as sent. Wait until they confirm it. Do not send gold again.', 'text-yellow-400']
    case 'confirmed': return ['They have the gold: this payout is over.', 'text-green-400']
    case 'expired': return [sent_at ? `The gold was marked as sent, and the code ran out. ${admin_id === me ? 'Renew the code' : `${admin_name} can make another one`}. Do not send gold again.`
      : 'The code ran out before the payout was marked as sent.', 'text-amber-400']
    default: return [sent_at ? 'This payout was cancelled after it was marked as sent. Look at the trade in the game, and at the other payouts, before you send any gold.'
      : 'This payout was cancelled before it was marked as sent.', 'text-amber-400']
  }
}

interface PayoutPanelProps {
  kind: 'booster' | 'advertiser'
  /** Null: it is closed. */
  payout: ShownPayout | null
  /** The code of one that was started a moment ago. */
  started: PayoutCode | null
  onClose: () => void
  /** Something of it changed, or could not. */
  onChanged: () => void
}

/** A payout with its steps, who did each one, its code and what can be done with it, for the boosters and for the advertisers. */
export default function PayoutPanel({ kind, payout, started, onClose, onChanged }: PayoutPanelProps) {
  const { user } = useAuth()
  const { addToast } = useToast()
  const [seen, setSeen] = useState<PayoutCode | null>(null)
  const [isCopied, setIsCopied] = useState(false)
  const [asks, setAsks] = useState<'send' | 'cancel' | null>(null)
  const api = kind === 'booster' ? boosterPaymentsApi : advertiserPaymentsApi

  const close = () => {
    setSeen(null)
    setIsCopied(false)
    setAsks(null)
    onClose()
  }
  const failed = (what: keyof typeof FAILED) => (error: Error) => addToast({ type: 'error', title: FAILED[what], message: apiReason(error, 'Look at Active Payouts before you try again.') })

  const act = useMutation({
    mutationFn: ({ to, one }: { to: Act; one: ShownPayout }): Promise<{ data: { payment_code?: string } }> => {
      if (to === 'renew') return api.renewCode(one.id)
      if (to === 'send') return api.markSent(one.id)
      return kind === 'booster' ? boosterPaymentsApi.cancel(one.id) : advertiserPaymentsApi.cancel(one.id, !!one.sent_at)
    },
    onSuccess: ({ data }, { to, one }) => {
      const gold = `${formatGold(one.amount)} for ${one.payee.name}`
      if (to === 'renew') {
        setSeen({ id: one.id, code: data.payment_code! })
        addToast({ type: 'success', title: 'Code renewed', message: 'Do not send gold again.' })
      } else {
        close()
        addToast({ type: 'success', title: to === 'send' ? `${gold} marked as sent` : `Payout of ${gold} cancelled` })
      }
    },
    onError: (error: Error, { to }) => failed(to)(error),
    onSettled: () => {
      setAsks(null)
      onChanged()  // another admin can have changed it meanwhile
    },
  })
  const look = useMutation({
    mutationFn: (id: string) => api.getCode(id),
    onSuccess: ({ data }, id) => setSeen({ id, code: data.payment_code }),
    onError: (error: Error) => {
      failed('look')(error)
      onChanged()
    },
  })

  const isOpen = payout?.status === 'pending' || payout?.status === 'awaiting_confirmation'
  const code = isOpen ? [seen, started].find((one) => one?.id === payout?.id)?.code : undefined

  function footer(one: ShownPayout) {
    const isTheirs = one.admin_id === user?.id  // who started it is who has its code
    const isDraft = one.status === 'pending', ranOut = one.status === 'expired' && !!one.sent_at
    const paysSelf = paysThemselves(user, one.payee.id)
    // The gold of a booster that was sent is there. An advertiser can say that theirs never came
    const canCancel = !paysSelf && (isDraft || (kind === 'advertiser' && (one.status === 'awaiting_confirmation' || ranOut)))
    const busy = (to: Act) => act.isPending && act.variables.to === to
    return (
      <div className="flex flex-wrap justify-end gap-2">
        {isDraft && paysSelf && <p className="w-full text-sm text-gray-400">{ANOTHER_ADMIN_PAYS}</p>}
        <button type="button" onClick={close} className="btn-secondary text-sm mr-auto">Close</button>
        {canCancel && <button type="button" onClick={() => setAsks('cancel')} disabled={act.isPending} className="btn-danger text-sm">Cancel Payout</button>}
        {isTheirs && isOpen && (
          <button type="button" onClick={() => look.mutate(one.id)} disabled={look.isPending} className="btn-secondary text-sm inline-flex items-center gap-1.5">
            <Eye size={14} aria-hidden="true" /> {look.isPending ? 'Loading...' : 'View Code'}
          </button>
        )}
        {isTheirs && ranOut && !paysSelf && (
          <button type="button" onClick={() => act.mutate({ to: 'renew', one })} disabled={act.isPending} className="btn-primary text-sm">{busy('renew') ? 'Saving...' : 'Renew Code'}</button>
        )}
        {isDraft && !paysSelf && (
          <button type="button" onClick={() => setAsks('send')} disabled={act.isPending} className="btn-primary text-sm">{busy('send') ? 'Saving...' : 'Mark as Sent'}</button>
        )}
      </div>
    )
  }

  const [next, color] = payout ? whatIsNext(kind, payout, user?.id) : ['', '']
  const isOver = !!payout && ['expired', 'cancelled'].includes(payout.status)
  const gold = formatGold(payout?.amount ?? 0), name = payout?.payee.name

  return (
    <>
      <SlidePanel isOpen={payout !== null} onClose={close} title="Payout Detail" footer={payout && footer(payout)}>
        {payout && (
          <div className="space-y-4">
            {code && (
              <div className="p-4 bg-wow-accent rounded-lg text-center">
                <p className="text-sm text-gray-400 mb-2">Payout Code</p>
                <div className="flex items-center justify-center gap-2">
                  <span className="text-2xl font-mono font-bold text-wow-gold tracking-wider break-all">{code}</span>
                  <button
                    type="button" aria-label="Copy to clipboard" className="w-11 h-11 shrink-0 flex items-center justify-center rounded text-gray-400 hover:text-white hover:bg-black/20 transition-colors"
                    onClick={async () => {
                      if (!await copy('Code', code)) return
                      setIsCopied(true)
                      setTimeout(() => setIsCopied(false), 2000)
                    }}
                  >
                    {isCopied ? <Check size={16} className="text-green-400" /> : <Copy size={16} />}
                  </button>
                </div>
              </div>
            )}

            <div className="space-y-3">
              <DetailRow label={kind === 'booster' ? 'Booster' : 'Advertiser'} value={payout.payee.name} />
              {payout.what && <DetailRow label={payout.what[0]}><span className="text-sm text-white text-right min-w-0 break-words">{payout.what[1]}</span></DetailRow>}
              <DetailRow label="Amount" value={gold} gold />
              <DetailRow label="Status"><StatusBadge kind="payout" status={payout.status} /></DetailRow>
              {payout.isWrittenDown && <DetailRow label="Written Down" value={`${formatDateTime(payout.created_at)} by ${payout.admin_name}`} />}
            </div>

            {payout.wrong_amount && (
              <p role="alert" className="text-sm text-red-400 bg-red-500/10 border border-red-500/30 rounded-lg p-3">
                {name} says that they got another amount: {payout.wrong_amount}
                {payout.status !== 'confirmed' && (
                  <span className="block text-gray-400 mt-1">
                    The gold was sent, so this payout cannot be cancelled. If some is missing, send the difference: they confirm it when it is right.
                  </span>
                )}
              </p>
            )}

            {!payout.isWrittenDown && (
              <div className="bg-wow-accent rounded-lg p-4">
                <h3 id="payout-steps" className="text-xs font-semibold text-gray-400 uppercase tracking-wider mb-3">Steps</h3>
                <ol aria-labelledby="payout-steps" className="space-y-3">
                  <LifecycleStep label="Started" actor={payout.admin_name} timestamp={payout.created_at} reached active={payout.status === 'pending'} />
                  <LifecycleStep
                    label="Sent" terminal={isOver} actor={payout.admin_name} timestamp={payout.sent_at} reached={!!payout.sent_at} active={payout.status === 'awaiting_confirmation'}
                  />
                  <LifecycleStep
                    label="Confirmed" terminal={isOver} actor={name} timestamp={payout.confirmed_at} reached={payout.status === 'confirmed'} active={payout.status === 'confirmed'}
                  />
                </ol>
                <p className={`text-sm mt-3 ${color}`}>{next}</p>
              </div>
            )}
          </div>
        )}
      </SlidePanel>

      <ConfirmAction
        isOpen={asks === 'send' && payout !== null}
        onConfirm={() => payout && act.mutate({ to: 'send', one: payout })}
        onCancel={() => setAsks(null)}
        title="Mark as Sent?"
        message={`Have you given ${gold} to ${name} in the game? ${kind === 'booster'
          ? 'They are told in Discord, with the code to confirm it. Once it is marked as sent, this payout cannot be cancelled.'
          : 'They get no notice of it. They confirm it with the code, which the admin who started the payout gives them. Once it is marked as sent, this payout can only be cancelled if the gold never arrived.'}`}
        confirmLabel="Mark as Sent"
        variant="warning"
        isPending={act.isPending}
      />
      <ConfirmAction
        isOpen={asks === 'cancel' && payout !== null}
        onConfirm={() => payout && act.mutate({ to: 'cancel', one: payout })}
        onCancel={() => setAsks(null)}
        title="Cancel Payout"
        message={[
          payout?.sent_at ? 'This gold is marked as sent. Cancel it only if it never arrived, or it could be paid twice.' : 'Only cancel it if no gold was sent.',
          `The ${gold} of ${name} waits in the queue again, and its code stops working.`,
          kind === 'advertiser' && payout?.status !== 'expired' && 'They are told.',
        ].filter(Boolean).join(' ')}
        confirmLabel="Cancel Payout"
        cancelLabel="Keep It"
        isPending={act.isPending}
      />
    </>
  )
}
