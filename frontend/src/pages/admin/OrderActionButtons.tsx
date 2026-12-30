import { Order } from '../../services/api'
import { nextStage } from '../../utils/boostSteps'
import { CheckCircle, ChevronsRight, XCircle, CreditCard, UserPlus, RefreshCw, Shield, Users } from 'lucide-react'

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
  completeOrderIsPending: boolean
  advanceIsPending: boolean
  onConfirmPayment: () => void
  onRejectPayment: () => void
  onRecordPayment: () => void
  onChangeTeam: () => void
  onAssignBooster: () => void
  onReassignBooster: () => void
  onAdvance: (step: string) => void
  onComplete: () => void
  onCancel: () => void
  onPartialReview: () => void
  onOverrideStatus: () => void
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
  completeOrderIsPending,
  advanceIsPending,
  onConfirmPayment,
  onRejectPayment,
  onRecordPayment,
  onChangeTeam,
  onAssignBooster,
  onReassignBooster,
  onAdvance,
  onComplete,
  onCancel,
  onPartialReview,
  onOverrideStatus,
}: OrderActionButtonsProps) {
  const stage = isBeingDone ? nextStage(order.current_step) : undefined
  return (
    <div className="flex flex-wrap gap-2">
      {(hasPaymentSubmission || isWaitingWithBalance) && (
        <button
          onClick={onConfirmPayment}
          className="text-sm bg-green-600 hover:bg-green-700 px-4 py-2 rounded font-medium transition-colors flex items-center gap-1.5"
        >
          <CheckCircle size={14} />
          Confirm Payment
        </button>
      )}
      {hasPaymentSubmission && (
        <button
          onClick={onRejectPayment}
          className="text-sm bg-red-600 hover:bg-red-700 px-4 py-2 rounded font-medium transition-colors flex items-center gap-1.5"
        >
          <XCircle size={14} />
          Reject Payment
        </button>
      )}
      {canRecordManualPayment && (
        <button
          onClick={onRecordPayment}
          className="text-sm bg-green-600 hover:bg-green-700 px-4 py-2 rounded font-medium transition-colors flex items-center gap-1.5"
        >
          <CreditCard size={14} />
          Record Payment
        </button>
      )}
      {canChangeTeam && (
        <button
          onClick={onChangeTeam}
          className="text-sm bg-purple-600 hover:bg-purple-700 px-4 py-2 rounded font-medium transition-colors flex items-center gap-1.5"
        >
          <Users size={14} />
          Boosters Needed
        </button>
      )}
      {canAssign && (
        <button
          onClick={onAssignBooster}
          className="text-sm bg-blue-600 hover:bg-blue-700 px-4 py-2 rounded font-medium transition-colors flex items-center gap-1.5"
        >
          <UserPlus size={14} />
          Assign Booster
        </button>
      )}
      {canReassign && (
        <button
          onClick={onReassignBooster}
          className="text-sm bg-purple-600 hover:bg-purple-700 px-4 py-2 rounded font-medium transition-colors flex items-center gap-1.5"
        >
          <RefreshCw size={14} />
          Reassign Booster
        </button>
      )}
      {stage && (
        <button
          onClick={() => onAdvance(stage.value)}
          disabled={advanceIsPending}
          className="text-sm bg-blue-600 hover:bg-blue-700 px-4 py-2 rounded font-medium transition-colors disabled:opacity-50 flex items-center gap-1.5"
        >
          <ChevronsRight size={14} />
          Advance to: {stage.label}
        </button>
      )}
      {isBeingDone && (
        <button
          onClick={onComplete}
          disabled={completeOrderIsPending}
          className="text-sm bg-wow-gold text-black px-4 py-2 rounded font-medium hover:bg-wow-gold/80 transition-colors disabled:opacity-50 flex items-center gap-1.5"
        >
          <CheckCircle size={14} />
          Complete
        </button>
      )}
      {canCancel && (
        <button
          onClick={onCancel}
          className="text-sm border border-red-500 text-red-400 px-4 py-2 rounded font-medium hover:bg-red-500/20 transition-colors flex items-center gap-1.5"
        >
          <XCircle size={14} />
          Cancel
        </button>
      )}
      {isBeingDone && (
        <button
          onClick={onPartialReview}
          className="text-sm border border-yellow-500 text-yellow-400 px-4 py-2 rounded font-medium hover:bg-yellow-500/20 transition-colors flex items-center gap-1.5"
        >
          <Shield size={14} />
          Review Partial
        </button>
      )}
      <button
        onClick={onOverrideStatus}
        className="text-sm border border-orange-500 text-orange-400 px-4 py-2 rounded font-medium hover:bg-orange-500/20 transition-colors flex items-center gap-1.5"
      >
        <Shield size={14} />
        Override Status
      </button>
    </div>
  )
}
