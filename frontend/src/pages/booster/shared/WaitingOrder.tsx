import { useEffect, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { ConfirmAction } from '../../../components/admin/shared'
import { ordersApi, AssignedOrder, categoryName } from '../../../services/api'
import { apiReason } from '../../../utils/apiError'
import { formatDateTime, formatDuration, orderPrice, payoutEach } from '../../../utils/format'
import { soldAs } from '../../../utils/status'
import { GAME_ROLE_LABELS, nameOfKey } from '../../../utils/wow-constants'
import { OrderRow } from './OrderRow'
import RollCountdown, { deadline } from './RollCountdown'

const isOver = (until: string | null) => !!until && deadline(until).getTime() < Date.now()

/** If the time to answer ran out, from the second that it does. */
function useIsOver(until: string | null): boolean {
  const [over, setOver] = useState(() => isOver(until))
  useEffect(() => {
    setOver(isOver(until))
    if (!until) return
    const timer = setInterval(() => setOver(isOver(until)), 1000)
    return () => clearInterval(timer)
  }, [until])
  return over
}

/** An order that waits for the answer of a booster, in the list. */
export function WaitingRow({ order, isOpen, onOpen }: { order: AssignedOrder; isOpen: boolean; onOpen: () => void }) {
  const over = useIsOver(order.invitation_expires_at)
  return (
    <OrderRow
      number={order.order_number} name={soldAs(order)} about={`${order.character_name}-${order.character_realm} (${order.region.toUpperCase()})`}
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
    <div className="card p-6">
      <h2 className="text-xl font-bold text-wow-gold">{order.order_number}</h2>
      <p className="text-gray-400 break-words">{soldAs(order)}</p>
      {isTeam && (
        <p className="text-sm text-wow-gold mt-1 break-words">
          {order.invited_by ? `${order.invited_by} invites you` : 'Team invitation'} as {GAME_ROLE_LABELS[order.invitation_role ?? '']} · {order.required_boosters} boosters
        </p>
      )}
      {order.service_category && (
        <span className="text-xs px-2 py-0.5 rounded bg-purple-500/20 text-purple-400 mt-1 inline-block">
          {categoryName(order.service_category)}
        </span>
      )}

      {over ? (
        <p className="mt-6 text-red-400">
          The time to answer ran out, and {isTeam ? 'your place is free for another booster.' : 'this order goes back to the other boosters.'}
        </p>
      ) : order.invitation_expires_at && (
        <div className="mt-6 p-4 rounded-lg text-center bg-amber-500/10 border border-amber-500/30">
          <div className="text-sm text-gray-400 mb-1">Accept within</div>
          <div className="text-3xl font-bold"><RollCountdown endTime={order.invitation_expires_at} /></div>
        </div>
      )}

      <div className="grid grid-cols-2 gap-4 text-sm mt-6 [&_.font-medium]:break-words">
        <div>
          <span className="text-gray-500">Your Payout:</span>
          <div className="font-medium text-green-400">{payoutEach(order.payout_amount, order.required_boosters)}</div>
        </div>
        <div>
          <span className="text-gray-500">Total Gold:</span>
          <div className="font-medium text-wow-gold">{orderPrice(order)}</div>
        </div>
        <div>
          <span className="text-gray-500">Character:</span>
          <div className="font-medium">{order.character_name}</div>
        </div>
        <div>
          <span className="text-gray-500">Realm:</span>
          <div className="font-medium">{order.character_realm}</div>
        </div>
        {order.character_class && (
          <div>
            <span className="text-gray-500">Class:</span>
            <div className="font-medium">{nameOfKey(order.character_class)}</div>
          </div>
        )}
        <div>
          <span className="text-gray-500">Region:</span>
          <div className="font-medium uppercase">{order.region}</div>
        </div>
        <div>
          <span className="text-gray-500">Faction:</span>
          <div className="font-medium capitalize">{order.faction}</div>
        </div>
        {order.estimated_minutes != null && (
          <div>
            <span className="text-gray-500">Est. Duration:</span>
            <div className="font-medium">{formatDuration(order.estimated_minutes)}</div>
          </div>
        )}
        <div className="col-span-2">
          <span className="text-gray-500">Created:</span>
          <div className="font-medium">{formatDateTime(order.created_at)}</div>
        </div>
        {order.notes && (
          <div className="col-span-2">
            <span className="text-gray-500">Notes:</span>
            <div className="mt-1 p-3 bg-midnight-void/50 rounded text-gray-300 break-words">
              {order.notes}
            </div>
          </div>
        )}
      </div>

      {!over && (
        <div className="flex flex-wrap gap-3 mt-6">
          <button
            type="button"
            onClick={() => setAsksToDecline(true)}
            disabled={answer.isPending}
            className="flex-1 py-3 px-6 rounded-lg font-medium text-sm border border-red-500/40 text-red-400 hover:bg-red-500/10 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
          >
            Decline
          </button>
          <button
            type="button"
            onClick={() => answer.mutate('accept')}
            disabled={answer.isPending}
            className="flex-[2] py-3 px-6 rounded-lg font-bold text-lg bg-green-600 hover:bg-green-500 text-white transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {answer.isPending && answer.variables === 'accept' ? 'Accepting...' : isTeam ? 'Accept Invitation' : 'Accept Order'}
          </button>
        </div>
      )}

      <ConfirmAction
        isOpen={asksToDecline}
        title={isTeam ? 'Decline Invitation?' : 'Decline Order?'}
        message={isTeam ? 'Declining frees your place for another booster.' : 'It goes back to the other boosters, who can roll for it.'}
        confirmLabel={isTeam ? 'Decline Invitation' : 'Decline Order'}
        isPending={answer.isPending}
        onConfirm={() => answer.mutate('decline')}
        onCancel={() => setAsksToDecline(false)}
      />
    </div>
  )
}
