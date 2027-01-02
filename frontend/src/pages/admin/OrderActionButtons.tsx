import { Link } from 'react-router'
import { ROUTES } from '../../constants/routes'
import { Order } from '../../services/api'
import { nextStage } from '../../utils/boostSteps'
import { CheckCircle, ChevronsRight, CircleDashed, Dice6, XCircle, CreditCard, UserPlus, RefreshCw, Scale, Shield, Users } from 'lucide-react'

/** What a button of the page opens under all of them. */
export type OrderForm = 'payment' | 'reject' | 'team' | 'assign' | 'reassign' | 'partial' | 'dispute' | 'override'

const SIZE = 'text-sm inline-flex items-center justify-center gap-1.5'

interface OrderActionButtonsProps {
  order: Order
  hasPaymentSubmission: boolean
  isWaitingWithBalance: boolean
  canRecordManualPayment: boolean
  canChangeTeam: boolean
  canAssign: boolean
  canReassign: boolean
  /** In progress, and not a seat: a seat starts and ends with its run. */
  isBeingDone: boolean
  canCancel: boolean
  /** It is paid and not cancelled. The one that it has open goes before another one. */
  canDispute: boolean
  completeOrderIsPending: boolean
  advanceIsPending: boolean
  /** Only in the local demo, whose rolls last for minutes. */
  onEndRoll?: () => void
  endRollIsPending: boolean
  openForm: OrderForm | null
  onForm: (form: OrderForm) => void
  onConfirmPayment: () => void
  onAdvance: (step: string) => void
  onComplete: () => void
  onCancel: () => void
}

export default function OrderActionButtons({
  order,
  hasPaymentSubmission,
  isWaitingWithBalance,
  canRecordManualPayment,
  canChangeTeam,
  canAssign,
  canReassign,
  isBeingDone,
  canCancel,
  canDispute,
  completeOrderIsPending,
  advanceIsPending,
  onEndRoll,
  endRollIsPending,
  openForm,
  onForm,
  onConfirmPayment,
  onAdvance,
  onComplete,
  onCancel,
}: OrderActionButtonsProps) {
  const stage = isBeingDone ? nextStage(order.current_step) : undefined
  const canConfirm = hasPaymentSubmission || isWaitingWithBalance
  // What the order waits for. Everything else can be done, and is not what comes now. A roll ends by itself, and assigning somebody throws it away
  const next = canConfirm ? 'confirm' : canRecordManualPayment ? 'payment' : onEndRoll ? 'roll' : canAssign && !['pending', 'rolling'].includes(order.status) ? 'assign'
    : stage ? 'advance' : isBeingDone ? 'complete' : null
  const look = (what: string) => `${next === what ? 'btn-primary' : 'btn-secondary'} ${SIZE}`
  const opens = (form: OrderForm) => ({ type: 'button' as const, onClick: () => onForm(form), 'aria-expanded': openForm === form })
  return (
    <div className="flex flex-wrap gap-2">
      {canConfirm && (
        <button type="button" onClick={onConfirmPayment} className={look('confirm')}>
          <CheckCircle size={14} />
          Confirm Payment
        </button>
      )}
      {canRecordManualPayment && (
        <button {...opens('payment')} className={look('payment')}>
          <CreditCard size={14} />
          Record Payment
        </button>
      )}
      {onEndRoll && (
        <button type="button" onClick={onEndRoll} disabled={endRollIsPending} className={look('roll')}>
          <Dice6 size={14} />
          End Roll
        </button>
      )}
      {stage && (
        <button type="button" onClick={() => onAdvance(stage.value)} disabled={advanceIsPending} className={look('advance')}>
          <ChevronsRight size={14} />
          Advance to: {stage.label}
        </button>
      )}
      {isBeingDone && (
        <button type="button" onClick={onComplete} disabled={completeOrderIsPending} className={look('complete')}>
          <CheckCircle size={14} />
          Complete
        </button>
      )}
      {canAssign && (
        <button {...opens('assign')} className={look('assign')}>
          <UserPlus size={14} />
          Assign Booster
        </button>
      )}
      {canReassign && (
        <button {...opens('reassign')} className={look('reassign')}>
          <RefreshCw size={14} />
          Reassign Booster
        </button>
      )}
      {canChangeTeam && (
        <button {...opens('team')} className={look('team')}>
          <Users size={14} />
          Change Boosters Needed
        </button>
      )}
      {hasPaymentSubmission && (
        <button {...opens('reject')} className={`btn-danger ${SIZE}`}>
          <XCircle size={14} />
          Reject Payment
        </button>
      )}
      {canCancel && (
        <button type="button" onClick={onCancel} className={`btn-danger ${SIZE}`}>
          <XCircle size={14} />
          Cancel Order
        </button>
      )}
      {isBeingDone && (
        <button {...opens('partial')} className={look('partial')}>
          <CircleDashed size={14} />
          Partly Done
        </button>
      )}
      {order.open_dispute_id ? (
        <Link to={ROUTES.adminDispute(order.open_dispute_id)} className={`btn-secondary ${SIZE}`}>
          <Scale size={14} />
          See the Dispute
        </Link>
      ) : canDispute && (
        <button {...opens('dispute')} className={look('dispute')}>
          <Scale size={14} />
          Open a Dispute
        </button>
      )}
      <button {...opens('override')} className={look('override')}>
        <Shield size={14} />
        Change Status
      </button>
    </div>
  )
}
