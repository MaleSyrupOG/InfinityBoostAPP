import type { ReactNode } from 'react'
import { toast } from 'sonner'
import RollCountdown from '../pages/booster/shared/RollCountdown'
import { GAME_ROLE_LABELS } from './wow-constants'
import { counted } from './format'

const ASSIGNED = 'assigned-'
const INVITED = 'invited-'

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

/**
 * A pop-up that somebody has to do something about. It has its own id and its own place on the
 * screen, so that no other pop-up replaces or covers it.
 */
function showTask(id: string, title: string, description: ReactNode, label: string, onClick: () => void) {
  toast.success(title, {
    id,
    description,
    duration: 15_000,
    position: 'top-center',
    closeButton: true,
    action: { label, onClick },
    actionButtonStyle: { height: 36 }, // a finger has to hit it
  })
}

/** The time left to answer. Once it is over, the pop-up goes away. */
function TimeLeft({ until, id }: { until: string; id: string }) {
  // A timer role: a screen reader must not read it again every second.
  return <>Time left to accept: <span role="timer"><RollCountdown endTime={until} onEnd={() => toast.dismiss(id)} /></span></>
}

interface Invitation {
  order_id?: string
  order_number?: string
  invitation_expires_at?: string | null
}

/** Tells the winner of a roll that the order waits for their answer, until their time is over. */
export function showAssigned({ order_id, order_number, invitation_expires_at }: Invitation, onReview: () => void) {
  // One id per invitation. sonner keeps a dismissal for the next frame, and a hidden tab has none:
  // when somebody looks, it must not take away the pop-up of a later win.
  const id = `${ASSIGNED}${order_id}-${invitation_expires_at ?? ''}`
  dismissAssigned(order_id, id)
  showTask(id, 'Order Assigned', (
    <>
      You've been assigned order {order_number}!{' '}
      {invitation_expires_at ? <TimeLeft until={invitation_expires_at} id={id} /> : 'Review and accept it.'}
    </>
  ), 'Review', onReview)
}

/** Takes away the pop-ups of the winner, of one order or of all of them, except one. */
export function dismissAssigned(orderId = '', except?: string) {
  for (const { id } of toast.getToasts()) {
    if (id !== except && String(id).startsWith(ASSIGNED + orderId)) toast.dismiss(id)
  }
}

interface TeamInvitation extends Invitation {
  invitation_id?: string
  invited_by?: string
  role?: string
}

/** Tells somebody who invites them to a team, and as what, until their time is over. */
export function showInvitation({ order_number, invitation_id, invited_by, role, invitation_expires_at }: TeamInvitation, onReview: () => void) {
  const id = INVITED + invitation_id
  showTask(id, 'Team Invitation', (
    <>
      {invited_by} invites you to order {order_number} as {GAME_ROLE_LABELS[role ?? '']}.{' '}
      {invitation_expires_at && <TimeLeft until={invitation_expires_at} id={id} />}
    </>
  ), 'Review', onReview)
}

/**
 * Takes away the pop-up of one invitation, or of all of them. Not with the changes of the order: the
 * answers of the others change it too.
 */
export function dismissInvitation(invitationId = '') {
  for (const { id } of toast.getToasts()) {
    if (String(id).startsWith(INVITED + invitationId)) toast.dismiss(id)
  }
}

interface Lead {
  order_id?: string
  order_number?: string
  required_boosters?: number
  /** How many boosters are missing. Whoever wins the roll of a team begins it alone. */
  missing?: number
}

/** Tells whoever leads a team, by its roll or because an admin chose them: they have nothing to accept. */
export function showLead({ order_id, order_number, required_boosters = 2, missing = required_boosters - 1 }: Lead, onBuild: () => void) {
  showTask(`lead-${order_id}`, 'You Lead a Team', `You lead order ${order_number}. ${missing
    ? `Invite ${counted(missing, 'more booster')} to start it.`
    : 'The team is complete: start it when everybody is ready.'}`, missing ? 'Build Team' : 'Open Team', onBuild)
}
