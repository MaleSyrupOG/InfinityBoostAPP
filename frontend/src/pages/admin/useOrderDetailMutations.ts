import { useMutation, useQueryClient } from '@tanstack/react-query'
import { ordersApi, adminApi } from '../../services/api'
import type { OrderPayment } from '../../services/api'
import type { Toast } from '../../components/admin/shared'
import type { Team } from '../../utils/team'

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
  setRemoveBoosterTarget: (v: { id: string; name: string } | null) => void
  setShowPartialApproveConfirm: (v: boolean) => void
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
  setRemoveBoosterTarget,
  setShowPartialApproveConfirm,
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

  const completeOrderMutation = useMutation({
    mutationFn: (oid: string) => ordersApi.complete(oid),
    onSuccess: () => {
      invalidateAll()
      addToast({ type: 'success', title: 'Order completed' })
    },
    onError: (error: Error) => {
      addToast({ type: 'error', title: 'Complete failed', message: error.message })
    },
  })

  const recordPaymentMutation = useMutation({
    mutationFn: (data: OrderPayment) => adminApi.recordPayment(data),
    onSuccess: () => {
      invalidateAll()
      setShowPaymentForm(false)
      addToast({ type: 'success', title: 'Payment recorded' })
    },
    onError: (error: any) => {
      invalidateAll()  // the team goes first and can be saved already
      addToast({ type: 'error', title: 'Payment failed', message: error.response?.data?.detail || error.message })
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
      addToast({ type: 'error', title: 'Update failed', message: error.response?.data?.detail || error.message })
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
      if (error.response?.status === 409) {
        addToast({ type: 'error', title: 'Conflict', message: 'This order was modified by another admin. Refreshing data.' })
        invalidateAll()
      } else {
        addToast({ type: 'error', title: 'Assign failed', message: error.response?.data?.detail || error.message })
      }
    },
  })

  const cancelOrderMutation = useMutation({
    mutationFn: (oid: string) =>
      ordersApi.update(oid, { status: 'cancelled' }),
    onSuccess: () => {
      invalidateAll()
      setCancelTarget(null)
      addToast({ type: 'success', title: 'Order cancelled' })
    },
    onError: (error: any) => {
      if (error.response?.status === 409) {
        addToast({ type: 'error', title: 'Conflict', message: 'This order was modified by another admin. Refreshing data.' })
        invalidateAll()
      } else {
        addToast({ type: 'error', title: 'Cancel failed', message: error.response?.data?.detail || error.message })
      }
    },
  })

  const confirmPaymentMutation = useMutation({
    mutationFn: (oid: string) => adminApi.confirmPayment(oid),
    onSuccess: () => {
      invalidateAll()
      setConfirmPaymentTarget(null)
      addToast({ type: 'success', title: 'Payment confirmed', message: 'Order advanced to CONFIRMED' })
    },
    onError: (error: Error) => {
      addToast({ type: 'error', title: 'Confirm payment failed', message: error.message })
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
      addToast({ type: 'error', title: 'Reject payment failed', message: error.message })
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
      if (error.response?.status === 409) {
        addToast({ type: 'error', title: 'Conflict', message: 'This order was modified by another admin. Refreshing data.' })
        invalidateAll()
        setOverrideConfirmPending(false)
      } else {
        addToast({ type: 'error', title: 'Override failed', message: error.response?.data?.detail || error.message })
      }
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
      if (error.response?.status === 409) {
        addToast({ type: 'error', title: 'Conflict', message: 'This order was modified by another admin. Refreshing data.' })
        invalidateAll()
      } else {
        addToast({ type: 'error', title: 'Reassign failed', message: error.response?.data?.detail || error.message })
      }
    },
  })

  const removeBoosterMutation = useMutation({
    mutationFn: ({ orderId, boosterId }: { orderId: string; boosterId: string }) =>
      adminApi.removeBooster(orderId, boosterId),
    onSuccess: () => {
      invalidateAll()
      setRemoveBoosterTarget(null)
      addToast({ type: 'success', title: 'Booster removed', message: 'The booster has been removed from the group' })
    },
    onError: (error: any) => {
      addToast({ type: 'error', title: 'Remove failed', message: error.response?.data?.detail || error.message })
    },
  })

  const extendTimeoutMutation = useMutation({
    mutationFn: ({ orderId, minutes }: { orderId: string; minutes: number }) =>
      adminApi.extendAssemblyTimeout(orderId, minutes),
    onSuccess: () => {
      invalidateAll()
      addToast({ type: 'success', title: 'Timeout extended', message: 'Assembly timeout has been extended' })
    },
    onError: (error: any) => {
      addToast({ type: 'error', title: 'Extend failed', message: error.response?.data?.detail || error.message })
    },
  })

  const partialApproveMutation = useMutation({
    mutationFn: (oid: string) =>
      adminApi.partialApproveAssembly(oid),
    onSuccess: () => {
      invalidateAll()
      setShowPartialApproveConfirm(false)
      addToast({ type: 'success', title: 'Partial approve', message: 'Assembly approved with current team' })
    },
    onError: (error: any) => {
      setShowPartialApproveConfirm(false)
      addToast({ type: 'error', title: 'Approve failed', message: error.response?.data?.detail || error.message })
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
      if (error.response?.status === 409) {
        addToast({ type: 'error', title: 'Conflict', message: 'This order was modified by another admin. Refreshing data.' })
        invalidateAll()
      } else {
        addToast({ type: 'error', title: 'Review failed', message: error.response?.data?.detail || error.message })
      }
    },
  })

  return {
    invalidateAll,
    completeOrderMutation,
    recordPaymentMutation,
    changeTeamMutation,
    assignBoosterMutation,
    cancelOrderMutation,
    confirmPaymentMutation,
    rejectPaymentMutation,
    overrideStatusMutation,
    reassignBoosterMutation,
    removeBoosterMutation,
    extendTimeoutMutation,
    partialApproveMutation,
    partialCompletionMutation,
  }
}
