import { useState, useEffect } from 'react'
import type { Order } from '../../services/api'
import { cancellationMessage } from '../../utils/admin'
import { ConfirmAction } from './shared'

interface CancelOrderDialogProps {
  /** Null: it is closed. */
  order: Order | null
  isPending: boolean
  onConfirm: (cancel: { orderId: string; reason?: string }) => void
  onClose: () => void
}

/** An admin cancels an order, with the reason if they want: /admin cancel of Discord asks for it too. */
export default function CancelOrderDialog({ order, isPending, onConfirm, onClose }: CancelOrderDialogProps) {
  const [reason, setReason] = useState('')
  useEffect(() => {
    if (!order) setReason('')
  }, [order])

  return (
    <ConfirmAction
      isOpen={order !== null}
      onConfirm={() => order && onConfirm({ orderId: order.id, reason: reason.trim() || undefined })}
      onCancel={onClose}
      title="Cancel Order"
      message={cancellationMessage(order)}
      confirmLabel="Cancel Order"
      variant="danger"
      requireConfirmText="CANCEL"
      isPending={isPending}
    >
      <div className="mt-4">
        <label htmlFor="cancel-reason" className="block text-xs text-gray-400 mb-1">Reason (optional)</label>
        <textarea
          id="cancel-reason"
          aria-describedby="cancel-reason-hint"
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          maxLength={500}
          rows={2}
          className="input w-full"
        />
        <p id="cancel-reason-hint" className="text-xs text-gray-500 mt-1">
          The customer and the boosters of the order read it, here and in Discord.
        </p>
      </div>
    </ConfirmAction>
  )
}
