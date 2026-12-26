import type { ReactNode } from 'react'
import { toast } from 'sonner'
import RollCountdown from '../pages/booster/shared/RollCountdown'

const ASSIGNED = 'assigned-'

/**
 * A pop-up for a live message. The next one about the same order takes its place, and sonner
 * keeps every option that the new one leaves out: always give them all.
 */
export function showNotice(
  type: 'info' | 'success' | 'warning' | 'error',
  title: string,
  description?: ReactNode,
  orderId?: string,
  duration = 5000,
) {
  toast[type](title, { id: orderId && `order-${orderId}`, description, duration })
}

interface Invitation {
  order_id?: string
  order_number?: string
  invitation_expires_at?: string | null
}

/**
 * Tells the winner of a roll that the order waits for their answer, until their time is over. It has
 * its own id and its own place on the screen, so that no other pop-up replaces or covers it.
 */
export function showAssigned({ order_id, order_number, invitation_expires_at }: Invitation, onReview: () => void) {
  // One id per invitation. sonner keeps a dismissal for the next frame, and a hidden tab has none:
  // when somebody looks, it must not take away the pop-up of a later win.
  const id = `${ASSIGNED}${order_id}-${invitation_expires_at ?? ''}`
  dismissAssigned(order_id, id)
  toast.success('Order Assigned', {
    id,
    description: (
      <>
        You've been assigned order {order_number}!{' '}
        {invitation_expires_at
          // A timer role: a screen reader must not read it again every second.
          ? <>Time left to accept: <span role="timer"><RollCountdown endTime={invitation_expires_at} onEnd={() => toast.dismiss(id)} /></span></>
          : 'Review and accept it.'}
      </>
    ),
    duration: 15_000,
    position: 'top-center',
    closeButton: true,
    action: { label: 'Review', onClick: onReview },
    actionButtonStyle: { height: 36 }, // a finger has to hit it
  })
}

/** Takes away the pop-ups of the winner, of one order or of all of them, except one. */
export function dismissAssigned(orderId = '', except?: string) {
  for (const { id } of toast.getToasts()) {
    if (id !== except && String(id).startsWith(ASSIGNED + orderId)) toast.dismiss(id)
  }
}
