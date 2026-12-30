import { useMutation, useQueryClient } from '@tanstack/react-query'
import { ordersApi, adminApi, customerExperienceApi } from '../../services/api'
import type { CameWith, OrderPayment } from '../../services/api'
import type { Toast } from '../../components/admin/shared'
import { GAVE_IT_BACK } from '../../components/admin/NoSeatLeft'
import type { Team } from '../../utils/team'
import { apiReason } from '../../utils/apiError'

interface UseOrderDetailMutationsParams {
  orderId: string | undefined
  addToast: (toast: Omit<Toast, 'id'>) => void
  setShowPaymentForm: (v: boolean) => void
  setShowTeamForm: (v: boolean) => void
  setCancelTarget: (v: any) => void
  setConfirmPaymentTarget: (v: any) => void
  setShowRejectForm: (v: boolean) => void
  setRejectReason: (v: string) => void
  setShowOverrideForm: (v: boolean) => void
  setOverrideStatus: (v: string) => void
  setOverrideReason: (v: string) => void
  setOverrideConfirmPending: (v: boolean) => void
  setShowAssignForm: (v: boolean) => void
  setShowReassignForm: (v: boolean) => void
  setReassignBoosterId: (v: string) => void
  setReassignReason: (v: string) => void
  setShowPartialReview: (v: boolean) => void
  setPartialDecision: (v: 'complete' | 'reassign' | 'continue') => void
  setPartialReason: (v: string) => void
}

export function useOrderDetailMutations({
  orderId,
  addToast,
  setShowPaymentForm,
  setShowTeamForm,
  setCancelTarget,
  setConfirmPaymentTarget,
  setShowRejectForm,
  setRejectReason,
  setShowOverrideForm,
  setOverrideStatus,
  setOverrideReason,
  setOverrideConfirmPending,
  setShowAssignForm,
  setShowReassignForm,
  setReassignBoosterId,
  setReassignReason,
  setShowPartialReview,
  setPartialDecision,
  setPartialReason,
}: UseOrderDetailMutationsParams) {
  const queryClient = useQueryClient()

  function invalidateAll() {
    queryClient.invalidateQueries({ queryKey: ['order', orderId] })
    queryClient.invalidateQueries({ queryKey: ['admin-orders'] })
    queryClient.invalidateQueries({ queryKey: ['admin-stats'] })
    queryClient.invalidateQueries({ queryKey: ['admin-booster-earnings'] })
    queryClient.invalidateQueries({ queryKey: ['order-history', orderId] })
  }

  /** The reason of the API. Only a change that crossed with the one of somebody else has words of its own. */
  function refused(title: string, error: any) {
    const reason = apiReason(error, error.message)
    const isCrossed = error.response?.status === 409 && String(reason).includes('modified concurrently')
    addToast(isCrossed
      ? { type: 'error', title: 'Conflict', message: 'This order was modified by another admin. Refreshing data.' }
      : { type: 'error', title, message: reason })
    if (error.response?.status === 409) invalidateAll()
  }

  const completeOrderMutation = useMutation({
    mutationFn: (oid: string) => ordersApi.complete(oid),
    onSuccess: () => {
      invalidateAll()
      addToast({ type: 'success', title: 'Order completed' })
    },
    onError: (error: Error) => {
      addToast({ type: 'error', title: 'Complete failed', message: apiReason(error, error.message) })
    },
  })

  const advanceStageMutation = useMutation({
    mutationFn: ({ orderId, step }: { orderId: string; step: string }) => customerExperienceApi.updateTracking(orderId, step),
    onSuccess: () => {
      invalidateAll()
      addToast({ type: 'success', title: 'Stage updated' })
    },
    onError: (error: any) => {
      invalidateAll()  // its leader may have moved it meanwhile
      addToast({ type: 'error', title: 'Stage not updated', message: apiReason(error, error.message) })
    },
  })

  const recordPaymentMutation = useMutation({
    mutationFn: (data: OrderPayment) => adminApi.recordPayment(data),
    onSuccess: (_answer, { give_back }) => {
      invalidateAll()
      setShowPaymentForm(false)
      addToast(give_back ? GAVE_IT_BACK : { type: 'success', title: 'Payment recorded' })
    },
    onError: (error: any) => {
      invalidateAll()  // the team goes first and can be saved already
      addToast({ type: 'error', title: 'Payment failed', message: apiReason(error, error.message) })
    },
  })

  const changeTeamMutation = useMutation({
    mutationFn: ({ orderId, team }: { orderId: string; team: Team }) => adminApi.setOrderTeam(orderId, team),
    onSuccess: () => {
      invalidateAll()
      setShowTeamForm(false)
      addToast({ type: 'success', title: 'Boosters needed updated' })
    },
    onError: (error: any) => {
      invalidateAll()  // the order may have gone on meanwhile
      addToast({ type: 'error', title: 'Update failed', message: apiReason(error, error.message) })
    },
  })

  const assignBoosterMutation = useMutation({
    mutationFn: ({ orderId, boosterId, version }: { orderId: string; boosterId: string; version?: number }) =>
      adminApi.assignBooster(orderId, boosterId, version),
    onSuccess: () => {
      invalidateAll()
      setShowAssignForm(false)
      addToast({ type: 'success', title: 'Booster assigned' })
    },
    onError: (error: any) => {
      refused('Assign failed', error)
    },
  })

  const cancelOrderMutation = useMutation({
    mutationFn: ({ orderId, reason }: { orderId: string; reason?: string }) =>
      ordersApi.update(orderId, { status: 'cancelled', reason }),
    onSuccess: () => {
      invalidateAll()
      setCancelTarget(null)
      addToast({ type: 'success', title: 'Order cancelled' })
    },
    onError: (error: any) => {
      refused('Cancel failed', error)
    },
  })

  const confirmPaymentMutation = useMutation({
    mutationFn: ({ orderId, came }: { orderId: string; came?: CameWith }) => adminApi.confirmPayment(orderId, came),
    onSuccess: (_answer, { came }) => {
      invalidateAll()
      setConfirmPaymentTarget(null)
      addToast(came?.give_back ? GAVE_IT_BACK : { type: 'success', title: 'Payment confirmed', message: 'Order advanced to CONFIRMED' })
    },
    onError: (error: any) => {
      refused('Confirm payment failed', error)  // a seat can be taken meanwhile: the window offers to give the gold back
    },
  })

  const rejectPaymentMutation = useMutation({
    mutationFn: ({ orderId, reason }: { orderId: string; reason: string }) =>
      adminApi.rejectPayment(orderId, reason),
    onSuccess: () => {
      invalidateAll()
      setShowRejectForm(false)
      setRejectReason('')
      addToast({ type: 'success', title: 'Payment rejected', message: 'Customer will be notified' })
    },
    onError: (error: Error) => {
      addToast({ type: 'error', title: 'Reject payment failed', message: apiReason(error, error.message) })
    },
  })

  const overrideStatusMutation = useMutation({
    mutationFn: ({ orderId, status, reason, version }: { orderId: string; status: string; reason: string; version: number }) =>
      adminApi.overrideOrderStatus(orderId, status, reason, version),
    onSuccess: () => {
      invalidateAll()
      setShowOverrideForm(false)
      setOverrideStatus('')
      setOverrideReason('')
      setOverrideConfirmPending(false)
      addToast({ type: 'success', title: 'Status overridden', message: 'Order status has been updated' })
    },
    onError: (error: any) => {
      refused('Override failed', error)
      if (error.response?.status === 409) setOverrideConfirmPending(false)
    },
  })

  const reassignBoosterMutation = useMutation({
    mutationFn: ({ orderId, boosterId, reason, version }: { orderId: string; boosterId: string; reason: string; version: number }) =>
      adminApi.reassignBooster(orderId, boosterId, reason, version),
    onSuccess: () => {
      invalidateAll()
      setShowReassignForm(false)
      setReassignBoosterId('')
      setReassignReason('')
      addToast({ type: 'success', title: 'Booster reassigned', message: 'Order has been reassigned to a new booster' })
    },
    onError: (error: any) => {
      refused('Reassign failed', error)
    },
  })

  const partialCompletionMutation = useMutation({
    mutationFn: ({ orderId, decision, reason, version }: { orderId: string; decision: 'complete' | 'reassign' | 'continue'; reason: string; version: number }) =>
      adminApi.reviewPartialCompletion(orderId, decision, reason, version),
    onSuccess: (_data, variables) => {
      invalidateAll()
      setShowPartialReview(false)
      if (variables.decision === 'reassign') {
        setReassignReason(variables.reason)
        setShowReassignForm(true)
        addToast({ type: 'success', title: 'Review recorded', message: 'Now select a new booster to reassign.' })
      } else {
        addToast({ type: 'success', title: 'Review recorded', message: 'Partial completion review has been recorded' })
      }
      setPartialDecision('continue')
      setPartialReason('')
    },
    onError: (error: any) => {
      refused('Review failed', error)
    },
  })

  return {
    invalidateAll,
    completeOrderMutation,
    advanceStageMutation,
    recordPaymentMutation,
    changeTeamMutation,
    assignBoosterMutation,
    cancelOrderMutation,
    confirmPaymentMutation,
    rejectPaymentMutation,
    overrideStatusMutation,
    reassignBoosterMutation,
    partialCompletionMutation,
  }
}
