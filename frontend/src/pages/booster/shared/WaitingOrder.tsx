import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { ConfirmAction } from '../../../components/admin/shared'
import { ordersApi, AssignedOrder } from '../../../services/api'
import { apiReason } from '../../../utils/apiError'
import { payoutEach } from '../../../utils/format'
import { QUESTIONS, soldAs } from '../../../utils/status'
import { characterInRow } from './boosterHelpers'
import OrderFacts, { OrderHeading } from './OrderFacts'
import { OrderRow } from './OrderRow'
import RollCountdown, { useIsOver } from './RollCountdown'

/** An order that waits for the answer of a booster, in the list. */
export function WaitingRow({ order, isOpen, onOpen }: { order: AssignedOrder; isOpen: boolean; onOpen: () => void }) {
  const over = useIsOver(order.invitation_expires_at)
  return (
    <OrderRow
      number={order.order_number} name={soldAs(order)} about={characterInRow(order)}
      gold={payoutEach(order.payout_amount, order.required_boosters)} tone="amber" isOpen={isOpen} onOpen={onOpen}
      corner={order.invitation_expires_at && (
        <span className="text-xs">{over ? <span className="text-red-400">Expired</span> : <RollCountdown endTime={order.invitation_expires_at} />}</span>
      )}
    />
  )
}

/** The same order, with the two answers. */
export default function WaitingOrder({ order }: { order: AssignedOrder }) {
  const queryClient = useQueryClient()
  const [asksToDecline, setAsksToDecline] = useState(false)
  const over = useIsOver(order.invitation_expires_at)
  const isTeam = order.required_boosters > 1
  const question = isTeam ? QUESTIONS.declineInvitation : QUESTIONS.declineOrder

  const answer = useMutation({
    mutationFn: (says: 'accept' | 'decline') => {
      if (isTeam && order.invitation_id) return ordersApi.teamAction(order.id, `${order.invitation_id}/${says}`)
      return says === 'accept' ? ordersApi.acceptAssignment(order.id) : ordersApi.declineAssignment(order.id)
    },
    onSuccess: (_, says) => {
      if (says === 'decline') toast.info(isTeam ? 'Invitation declined.' : 'Order declined.')
      else toast.success(isTeam ? 'Accepted. You are in the team.' : 'Order accepted. It is in progress now.')
    },
    onError: (error, says) => toast.error(apiReason(error, `Failed to ${says} the ${isTeam ? 'invitation' : 'order'}`)),
    // Also when it is refused: it can wait for nobody any more. The buttons are off until the lists say it.
    onSettled: () => {
      setAsksToDecline(false)
      return Promise.all([['booster-orders'], ['orders']].map((queryKey) => queryClient.invalidateQueries({ queryKey })))
    },
  })

  return (
    <div className="card p-4 sm:p-6">
      <OrderHeading order={order} />
      {isTeam && (
        <p className="text-sm text-gray-300 break-words">
          {order.invited_by ? `${order.invited_by} invites you to the team.` : order.invitation_role === 'lead' ? 'You lead the team.' : 'You are invited to the team.'}
        </p>
      )}

      {over ? (
        <p className="mt-4 text-red-400">
          The time to answer ran out, and {isTeam ? 'your place is free for another booster.' : 'this order goes back to the other boosters.'}
        </p>
      ) : order.invitation_expires_at && (
        <div className="mt-4 p-4 rounded-lg text-center bg-amber-500/10 border border-amber-500/30">
          <div className="text-sm text-gray-400 mb-1">Accept within</div>
          <div className="text-3xl font-bold"><RollCountdown endTime={order.invitation_expires_at} /></div>
        </div>
      )}

      <div className="mt-6"><OrderFacts order={order} payout={order.payout_amount} /></div>

      {!over && (
        <div className="flex flex-wrap gap-3 mt-6">
          <button type="button" onClick={() => setAsksToDecline(true)} disabled={answer.isPending} className="btn-danger flex-1">Decline</button>
          <button type="button" onClick={() => answer.mutate('accept')} disabled={answer.isPending} className="btn-primary flex-[2]">
            {answer.isPending && answer.variables === 'accept' ? 'Accepting...' : isTeam ? 'Accept Invitation' : 'Accept Order'}
          </button>
        </div>
      )}

      <ConfirmAction
        isOpen={asksToDecline}
        title={question.title}
        message={question.message}
        confirmLabel={question.yes}
        isPending={answer.isPending}
        onConfirm={() => answer.mutate('decline')}
        onCancel={() => setAsksToDecline(false)}
      />
    </div>
  )
}
