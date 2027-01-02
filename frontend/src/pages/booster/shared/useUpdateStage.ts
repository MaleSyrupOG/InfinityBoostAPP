import { useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { customerExperienceApi } from '../../../services/api'
import { apiReason } from '../../../utils/apiError'
import { BOOST_STEPS } from '../../../utils/boostSteps'

/** Moves an order to its next stage. When it is refused it says why, and reads the stage that the order has now. */
export function useUpdateStage() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ orderId, step }: { orderId: string; step: string }) =>
      customerExperienceApi.updateTracking(orderId, step),
    onSuccess: (_data, { step }) => {
      toast.success(`Stage updated: ${BOOST_STEPS.find((s) => s.value === step)?.label || step}`)
    },
    onError: (error: { response?: { status?: number } }) => {
      toast.error(error.response?.status === 409
        ? 'This order has been reassigned'
        : apiReason(error, 'Failed to update progress'))
    },
    onSettled: (_data, _error, { orderId }) => {
      queryClient.invalidateQueries({ queryKey: ['tracking', orderId] })
      queryClient.invalidateQueries({ queryKey: ['booster-orders'] })
    },
  })
}
