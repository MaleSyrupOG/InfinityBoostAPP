import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { customerExperienceApi, type OrderScreenshot } from '../services/api'
import { apiReason } from '../utils/apiError'

/** The pictures of an order. The links of their files end: `renew` reads them again. */
export function useScreenshots(orderId: string | undefined, enabled = true) {
  const { data, error, refetch } = useQuery({
    queryKey: ['screenshots', orderId],
    queryFn: () => customerExperienceApi.getScreenshots(orderId!),
    enabled: enabled && !!orderId,
    refetchInterval: 60000,
  })
  // Whoever was taken out of the order keeps nothing of what they saw.
  const lost = (error as { response?: { status?: number } } | null)?.response?.status === 403
  const screenshots: OrderScreenshot[] = lost ? [] : data?.data || []
  return { screenshots, renew: () => { void refetch() } }
}

/** Adds a picture to an order, or says why it was refused. */
export function useUploadScreenshot() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ orderId, file, caption }: { orderId: string; file: File; caption?: string }) =>
      customerExperienceApi.uploadScreenshot(orderId, file, caption),
    onSuccess: () => { toast.success('Screenshot uploaded') },
    onError: (error) => { toast.error(apiReason(error, 'Failed to upload the screenshot')) },
    onSettled: (_data, _error, { orderId }) => queryClient.invalidateQueries({ queryKey: ['screenshots', orderId] }),
  })
}

export function useDeleteScreenshot() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ order_id, id }: OrderScreenshot) => customerExperienceApi.deleteScreenshot(order_id, id),
    onSuccess: () => { toast.success('Screenshot deleted') },
    onError: (error) => { toast.error(apiReason(error, 'Failed to delete the screenshot')) },
    onSettled: (_data, _error, { order_id }) => queryClient.invalidateQueries({ queryKey: ['screenshots', order_id] }),
  })
}
