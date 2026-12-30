import { useEffect, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { adminApi, type HandOverDecision as What } from '../../services/api'
import { apiReason } from '../../utils/apiError'
import { formatGold } from '../../utils/format'
import { refreshHandOvers } from '../../utils/handOver'
import { ConfirmAction, useToast } from './shared'

export interface Deciding {
  what: What
  orderNumber: string
  customer: string
  advertiser: string
  /** What the platform gives back from its own gold. */
  gold?: number
  isCancelled?: boolean
}

const WORDS: Record<What, (one: Deciding) => { title: string; message: string; done: string }> = {
  paid: ({ orderNumber, advertiser, customer }) => ({
    title: `It Was Paid to ${advertiser}`, done: `The gold of ${orderNumber} is with ${advertiser}`,
    message: `${customer} paid order ${orderNumber} to ${advertiser}, who has to hand it over from now. They hear it.`,
  }),
  not_arrived: ({ orderNumber, advertiser }) => ({
    title: 'It Did Not Arrive', done: `${advertiser} hands over ${orderNumber} again`,
    message: `You did not find what ${advertiser} says that they handed over of order ${orderNumber}. A mail can take an hour to arrive, so look again if it was sent just now. They read your reason, and the order goes on waiting.`,
  }),
  not_paid: ({ orderNumber, advertiser, customer, isCancelled }) => isCancelled ? {
    title: 'No Gold to Give Back', done: `Order ${orderNumber} is closed`,
    message: `Ask ${customer} first if they have it. ${advertiser} has no more gold of order ${orderNumber}, so nobody waits for it. The two of them read your reason.`,
  } : {
    title: 'Nobody Paid', done: `Order ${orderNumber} waits for its payment again`,
    message: `${customer} never paid ${advertiser} for order ${orderNumber}. It waits for its payment again, with the whole time. The two of them read your reason.`,
  },
  covered: ({ orderNumber, advertiser, customer, gold = 0 }) => ({
    title: 'Refund From the Platform', done: `The refund of ${orderNumber} is open`,
    message: `${advertiser} does not bring the ${formatGold(gold)} of order ${orderNumber}, and the platform gives it back to ${customer} from its own gold. `
      + `Do it only if you know that ${customer} paid: a screenshot of the trade, or ${advertiser} said that they have the gold. ${advertiser} owes it, and `
      + 'the other admins hear it.',
  }),
  undo: ({ orderNumber, advertiser }) => ({
    title: 'This Was a Mistake', done: `The gold of ${orderNumber} is not written down any more`,
    message: `Everything that was written down in order ${orderNumber} comes off, with what ${advertiser} kept, and you write it down again. If the order was `
      + 'paid, it waits again.',
  }),
}

/** One of the answers of an admin about the gold of a collected order that they cannot write down. The reason is always asked for. */
export default function HandOverDecision({ deciding, onClose }: { deciding: Deciding | null; onClose: () => void }) {
  const [reason, setReason] = useState('')
  const queryClient = useQueryClient()
  const { addToast } = useToast()
  useEffect(() => {
    if (!deciding) setReason('')
  }, [deciding])
  const words = deciding && WORDS[deciding.what](deciding)
  const decide = useMutation({
    mutationFn: () => adminApi.decideHandOver(deciding!.orderNumber, deciding!.what, reason.trim()),
    onSuccess: () => {
      addToast({ type: 'success', title: words!.done })
      onClose()
    },
    onError: (error: unknown) => {
      addToast({ type: 'error', title: 'Nothing was changed', message: apiReason(error, 'Try again.') })
      onClose()  // somebody can have changed it meanwhile: the list is read again
    },
    onSettled: () => refreshHandOvers(queryClient),
  })

  return (
    <ConfirmAction
      isOpen={deciding !== null}
      onConfirm={() => decide.mutate()}
      onCancel={onClose}
      title={words?.title ?? ''}
      message={words?.message ?? ''}
      confirmLabel="Confirm"
      variant="warning"
      isReady={reason.trim() !== ''}
      isPending={decide.isPending}
    >
      <div className="mt-4">
        <label htmlFor="decision-reason" className="block text-xs text-gray-400 mb-1">Reason</label>
        <textarea
          id="decision-reason" value={reason} onChange={(e) => setReason(e.target.value)} maxLength={500} rows={2} required className="input w-full"
        />
      </div>
    </ConfirmAction>
  )
}
