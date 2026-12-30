import { useMutation, useQueryClient } from '@tanstack/react-query'
import { marketingApi, FlashSale } from '../../../services/api'
import type { Toast } from '../../../components/admin/shared'
import { apiReason } from '../../../utils/apiError'

interface UseBundlesTabMutationsParams {
  addToast: (toast: Omit<Toast, 'id'>) => void
  setIsCreatingBundle: (v: boolean) => void
  setEditingBundle: (v: any) => void
  setDeleteBundleTarget: (v: string | null) => void
  setIsCreatingFlashSale: (v: boolean) => void
  setEditingFlashSale: (v: FlashSale | null) => void
  setDeleteFlashSaleTarget: (v: string | null) => void
  refetchBundles: () => Promise<any>
  refetchFlashSales: () => Promise<any>
}

export function useBundlesTabMutations({
  addToast,
  setIsCreatingBundle,
  setEditingBundle,
  setDeleteBundleTarget,
  setIsCreatingFlashSale,
  setEditingFlashSale,
  setDeleteFlashSaleTarget,
  refetchBundles,
  refetchFlashSales,
}: UseBundlesTabMutationsParams) {
  const queryClient = useQueryClient()

  const createBundleMutation = useMutation({
    mutationFn: (data: Parameters<typeof marketingApi.createBundle>[0]) => marketingApi.createBundle(data),
    onSuccess: async (response) => {
      await refetchBundles()
      queryClient.invalidateQueries({ queryKey: ['bundles'] })
      setIsCreatingBundle(false)
      if (response?.data?.price_warning) {
        addToast({ type: 'warning', title: 'Bundle created with price warning', message: response.data.price_warning.message })
      } else {
        addToast({ type: 'success', title: 'Bundle created' })
      }
    },
    onError: (err: any) => {
      addToast({ type: 'error', title: 'Failed to create bundle', message: apiReason(err, err.message) })
    },
  })

  const updateBundleMutation = useMutation({
    mutationFn: ({ id, data }: { id: string; data: Parameters<typeof marketingApi.updateBundle>[1] }) =>
      marketingApi.updateBundle(id, data),
    onSuccess: async (response) => {
      await refetchBundles()
      queryClient.invalidateQueries({ queryKey: ['bundles'] })
      setEditingBundle(null)
      if (response?.data?.price_warning) {
        addToast({ type: 'warning', title: 'Bundle updated with price warning', message: response.data.price_warning.message })
      } else {
        addToast({ type: 'success', title: 'Bundle updated' })
      }
    },
    onError: (err: any) => {
      addToast({ type: 'error', title: 'Failed to update bundle', message: apiReason(err, err.message) })
    },
  })

  const deleteBundleMutation = useMutation({
    mutationFn: (id: string) => marketingApi.deleteBundle(id),
    onSuccess: async () => {
      setDeleteBundleTarget(null)
      await refetchBundles()
      queryClient.invalidateQueries({ queryKey: ['bundles'] })
      addToast({ type: 'success', title: 'Bundle deleted' })
    },
    onError: (error: unknown) => {
      addToast({ type: 'error', title: 'Failed to delete bundle', message: apiReason(error, 'Unknown error') })
    },
  })

  const uploadBundleImageMutation = useMutation({
    mutationFn: ({ id, file }: { id: string; file: File }) =>
      marketingApi.uploadBundleImage(id, file),
    onSuccess: () => {
      refetchBundles()
      addToast({ type: 'success', title: 'Bundle image uploaded' })
    },
    onError: (err: any) => {
      addToast({ type: 'error', title: 'Failed to upload image', message: apiReason(err, err.message) })
    },
  })

  const deleteBundleImageMutation = useMutation({
    mutationFn: (id: string) => marketingApi.deleteBundleImage(id),
    onSuccess: () => {
      refetchBundles()
      addToast({ type: 'success', title: 'Bundle image deleted' })
    },
  })

  const createFlashSaleMutation = useMutation({
    mutationFn: (data: Parameters<typeof marketingApi.createFlashSale>[0]) =>
      marketingApi.createFlashSale(data),
    onSuccess: async () => {
      await refetchFlashSales()
      queryClient.invalidateQueries({ queryKey: ['flashSales'] })
      setIsCreatingFlashSale(false)
      addToast({ type: 'success', title: 'Flash sale created' })
    },
    onError: (err: any) => {
      addToast({ type: 'error', title: 'Failed to create flash sale', message: apiReason(err, err.message) })
    },
  })

  const updateFlashSaleMutation = useMutation({
    mutationFn: ({ id, data }: { id: string; data: Parameters<typeof marketingApi.updateFlashSale>[1] }) =>
      marketingApi.updateFlashSale(id, data),
    onSuccess: async () => {
      await refetchFlashSales()
      queryClient.invalidateQueries({ queryKey: ['flashSales'] })
      setEditingFlashSale(null)
      addToast({ type: 'success', title: 'Flash sale updated' })
    },
    onError: (err: any) => {
      addToast({ type: 'error', title: 'Failed to update flash sale', message: apiReason(err, err.message) })
    },
  })

  const deleteFlashSaleMutation = useMutation({
    mutationFn: (id: string) => marketingApi.deleteFlashSale(id),
    onSuccess: async () => {
      setDeleteFlashSaleTarget(null)
      await refetchFlashSales()
      queryClient.invalidateQueries({ queryKey: ['flashSales'] })
      addToast({ type: 'success', title: 'Flash sale deleted' })
    },
    onError: (error: unknown) => {
      addToast({ type: 'error', title: 'Failed to delete flash sale', message: apiReason(error, 'Unknown error') })
    },
  })

  return {
    createBundleMutation,
    updateBundleMutation,
    deleteBundleMutation,
    uploadBundleImageMutation,
    deleteBundleImageMutation,
    createFlashSaleMutation,
    updateFlashSaleMutation,
    deleteFlashSaleMutation,
  }
}
