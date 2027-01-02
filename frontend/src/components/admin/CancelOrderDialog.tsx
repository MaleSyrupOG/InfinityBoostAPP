import { useState, useEffect } from 'react'
import type { Order } from '../../services/api'
import { cancellationMessage } from '../../utils/admin'
import Field from '../ui/Field'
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
      cancelLabel="Keep It"
      variant="danger"
      requireConfirmText="CANCEL"
      isPending={isPending}
    >
      <div className="mt-4">
        <Field label="Reason" optional hint="The customer and the boosters of the order read it, here and in Discord.">
          {(control) => <textarea {...control} value={reason} onChange={(e) => setReason(e.target.value)} maxLength={500} rows={2} className="input w-full" />}
        </Field>
      </div>
    </ConfirmAction>
  )
}
