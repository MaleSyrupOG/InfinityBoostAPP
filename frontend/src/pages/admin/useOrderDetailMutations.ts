import { useMutation, useQueryClient } from '@tanstack/react-query'
import { ordersApi, adminApi, customerExperienceApi } from '../../services/api'
import type { OrderPayment, PaymentConfirmed } from '../../services/api'
import type { Toast } from '../../components/admin/shared'
import { GAVE_IT_BACK } from '../../components/admin/NoSeatLeft'
import type { Team } from '../../utils/team'
import type { OrderForm } from './OrderActionButtons'
import { apiReason, cameNoAnswer, goldReason } from '../../utils/apiError'
import { BOOST_STEPS } from '../../utils/boostSteps'
import { orderStatus } from '../../utils/status'
import { QUERY_KEYS } from '../../constants/queryKeys'

interface UseOrderDetailMutationsParams {
  orderId: string | undefined
  addToast: (toast: Omit<Toast, 'id'>) => void
  setCancelTarget: (v: any) => void
  setCompleteTarget: (v: any) => void
  setConfirmPaymentTarget: (v: any) => void
  setOverrideConfirmPending: (v: boolean) => void
  /** This form did what it was for. */
  formIsDone: (form: OrderForm) => void
  /** A review that ends in another booster: their form, with the reason that was written. */
  reassignInstead: (reason: string) => void
}

export function useOrderDetailMutations({
  orderId,
  addToast,
  setCancelTarget,
  setCompleteTarget,
  setConfirmPaymentTarget,
  setOverrideConfirmPending,
  formIsDone,
  reassignInstead,
}: UseOrderDetailMutationsParams) {
  const queryClient = useQueryClient()

  function invalidateAll() {
    queryClient.invalidateQueries({ queryKey: ['order', orderId] })
    queryClient.invalidateQueries({ queryKey: ['admin-orders'] })
    queryClient.invalidateQueries({ queryKey: ['admin-stats'] })
    queryClient.invalidateQueries({ queryKey: ['admin-booster-earnings'] })
    queryClient.invalidateQueries({ queryKey: QUERY_KEYS.owed })
    queryClient.invalidateQueries({ queryKey: ['order-history', orderId] })
  }

  /** The reason of the API. Only a change that crossed with the one of somebody else has words of its own. */
  function refused(title: string, error: any) {
    const reason = apiReason(error, error.message)
    const isCrossed = error.response?.status === 409 && String(reason).includes('modified concurrently')
    addToast(isCrossed
      ? { type: 'error', title: 'Another admin changed this order', message: 'Look at how it is now before you go on.' }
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
      addToast({ type: 'error', title: 'Failed to complete the order', message: apiReason(error, error.message) })
    },
    onSettled: () => setCompleteTarget(null),
  })

  const advanceStageMutation = useMutation({
    mutationFn: ({ orderId, step }: { orderId: string; step: string }) => customerExperienceApi.updateTracking(orderId, step),
    onSuccess: (_answer, { step }) => {
      invalidateAll()
      addToast({ type: 'success', title: `Stage changed to ${BOOST_STEPS.find(({ value }) => value === step)?.label ?? step}` })
    },
    onError: (error: any) => {
      invalidateAll()  // its leader may have moved it meanwhile
      addToast({ type: 'error', title: 'Failed to change the stage', message: apiReason(error, error.message) })
    },
  })

  const endRollMutation = useMutation({
    mutationFn: (oid: string) => ordersApi.endRoll(oid),
    onSuccess: ({ data }) => addToast({ type: 'success', title: data.winner_username ? `Team leader: ${data.winner_username}` : 'Nobody rolled, so the roll opens again' }),
    onError: (error: Error) => addToast({ type: 'error', title: 'Failed to end the roll', message: apiReason(error, 'Look at how the order is now, and try again.') }),
    onSettled: () => invalidateAll(),
  })

  const recordPaymentMutation = useMutation({
    mutationFn: (data: OrderPayment) => adminApi.recordPayment(data),
    onSuccess: (_answer, { give_back }) => {
      invalidateAll()
      formIsDone('payment')
      addToast(give_back ? GAVE_IT_BACK : { type: 'success', title: 'Payment recorded' })
    },
    onError: (error: any) => {
      invalidateAll()  // the team goes first and can be saved already
      addToast({ type: 'error', title: cameNoAnswer(error) ? 'It may be saved already' : 'Failed to record the payment', message: goldReason(error, error.message) })
    },
  })

  const changeTeamMutation = useMutation({
    mutationFn: ({ orderId, team }: { orderId: string; team: Team }) => adminApi.setOrderTeam(orderId, team),
    onSuccess: () => {
      invalidateAll()
      formIsDone('team')
      addToast({ type: 'success', title: 'Boosters needed updated' })
    },
    onError: (error: any) => {
      invalidateAll()  // the order may have gone on meanwhile
      addToast({ type: 'error', title: 'Failed to change the boosters needed', message: apiReason(error, error.message) })
    },
  })

  const assignBoosterMutation = useMutation({
    mutationFn: ({ orderId, boosterId, version }: { orderId: string; boosterId: string; version?: number }) =>
      adminApi.assignBooster(orderId, boosterId, version),
    onSuccess: () => {
      invalidateAll()
      formIsDone('assign')
      addToast({ type: 'success', title: 'Booster assigned' })
    },
    onError: (error: any) => {
      refused('Failed to assign the booster', error)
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
      refused('Failed to cancel the order', error)
    },
  })

  const confirmPaymentMutation = useMutation({
    mutationFn: ({ orderId, came }: { orderId: string; came?: PaymentConfirmed }) => adminApi.confirmPayment(orderId, came),
    onSuccess: (_answer, { came }) => {
      invalidateAll()
      setConfirmPaymentTarget(null)
      addToast(came?.give_back ? GAVE_IT_BACK : { type: 'success', title: 'Payment confirmed' })
    },
    onError: (error: any) => {
      refused('Failed to confirm the payment', error)  // a seat can be taken meanwhile: the window offers to give the gold back
    },
  })

  const rejectPaymentMutation = useMutation({
    mutationFn: ({ orderId, reason }: { orderId: string; reason: string }) =>
      adminApi.rejectPayment(orderId, reason),
    onSuccess: () => {
      invalidateAll()
      formIsDone('reject')
      addToast({ type: 'success', title: 'Payment rejected, and the customer is told' })
    },
    onError: (error: Error) => {
      addToast({ type: 'error', title: 'Failed to reject the payment', message: apiReason(error, error.message) })
    },
  })

  const overrideStatusMutation = useMutation({
    mutationFn: ({ orderId, status, reason, version }: { orderId: string; status: string; reason: string; version: number }) =>
      adminApi.overrideOrderStatus(orderId, status, reason, version),
    onSuccess: (_answer, { status }) => {
      invalidateAll()
      formIsDone('override')
      setOverrideConfirmPending(false)
      addToast({ type: 'success', title: `Status changed to ${orderStatus(status).label}` })
    },
    onError: (error: any) => {
      refused('Failed to change the status', error)
      if (error.response?.status === 409) setOverrideConfirmPending(false)
    },
  })

  const reassignBoosterMutation = useMutation({
    mutationFn: ({ orderId, boosterId, reason, version }: { orderId: string; boosterId: string; reason: string; version: number }) =>
      adminApi.reassignBooster(orderId, boosterId, reason, version),
    onSuccess: () => {
      invalidateAll()
      formIsDone('reassign')
      addToast({ type: 'success', title: 'Booster reassigned' })
    },
    onError: (error: any) => {
      refused('Failed to reassign the booster', error)
    },
  })

  const partialCompletionMutation = useMutation({
    mutationFn: ({ orderId, decision, reason, version }: { orderId: string; decision: 'complete' | 'reassign' | 'continue'; reason: string; version: number }) =>
      adminApi.reviewPartialCompletion(orderId, decision, reason, version),
    onSuccess: (_data, variables) => {
      invalidateAll()
      if (variables.decision === 'reassign') {
        reassignInstead(variables.reason)
        addToast({ type: 'success', title: 'Now choose the new booster' })
      } else {
        formIsDone('partial')
        addToast({ type: 'success', title: variables.decision === 'complete' ? 'Order completed' : 'The order goes on' })
      }
    },
    onError: (error: any) => {
      refused('Failed to save it', error)
    },
  })

  return {
    invalidateAll,
    completeOrderMutation,
    advanceStageMutation,
    endRollMutation,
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
