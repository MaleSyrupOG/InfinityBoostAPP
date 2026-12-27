import { useMutation, useQueryClient } from '@tanstack/react-query'
import { servicesApi, marketingApi, CreateServiceData, FlashSale } from '../../../services/api'
import type { Toast } from '../../../components/admin/shared'

/** Why the API refuses a sale: a text, the sale that it overlaps, or a list of fields with a wrong value. */
export function flashSaleError(err: any): string {
  const detail = err.response?.data?.detail
  if (Array.isArray(detail)) {
    return detail.map(({ loc, msg }: { loc: string[]; msg: string }) =>
      (loc[1] ? `${loc[1]}: ` : '') + msg.replace(/^Value error, /, '')).join('. ')
  }
  if (detail?.conflicting_sale) return `${detail.message}: ${detail.conflicting_sale.name}`
  return detail || err.message
}

interface UseServicesTabMutationsParams {
  addToast: (toast: Omit<Toast, 'id'>) => void
  setIsCreatingService: (v: boolean) => void
  setEditingService: (v: any) => void
  setDeleteServiceTarget: (v: string | null) => void
  setServiceImportResult: (v: any) => void
  setIsCreatingBundle: (v: boolean) => void
  setEditingBundle: (v: any) => void
  setDeleteBundleTarget: (v: string | null) => void
  setIsCreatingFlashSale: (v: boolean) => void
  setEditingFlashSale: (v: FlashSale | null) => void
  setDeleteFlashSaleTarget: (v: string | null) => void
  refetchServices: () => Promise<any>
  refetchBundles: () => Promise<any>
  refetchFlashSales: () => Promise<any>
}

export function useServicesTabMutations({
  addToast,
  setIsCreatingService,
  setEditingService,
  setDeleteServiceTarget,
  setServiceImportResult,
  setIsCreatingBundle,
  setEditingBundle,
  setDeleteBundleTarget,
  setIsCreatingFlashSale,
  setEditingFlashSale,
  setDeleteFlashSaleTarget,
  refetchServices,
  refetchBundles,
  refetchFlashSales,
}: UseServicesTabMutationsParams) {
  const queryClient = useQueryClient()

  const createServiceMutation = useMutation({
    mutationFn: (data: CreateServiceData) => servicesApi.create(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-services'] })
      queryClient.invalidateQueries({ queryKey: ['services'] })
      setIsCreatingService(false)
      addToast({ type: 'success', title: 'Service created' })
    },
    onError: (error: unknown) => {
      const axiosError = error as { response?: { data?: { detail?: string } } }
      addToast({ type: 'error', title: 'Failed to create service', message: axiosError.response?.data?.detail || 'Unknown error' })
    },
  })

  const updateServiceMutation = useMutation({
    mutationFn: ({ id, data }: { id: string; data: Partial<CreateServiceData> }) =>
      servicesApi.update(id, data),
    onError: (error: unknown) => {
      const axiosError = error as { response?: { data?: { detail?: string } } }
      addToast({ type: 'error', title: 'Failed to update service', message: axiosError.response?.data?.detail || 'Unknown error' })
    },
    onSuccess: async (response) => {
      setEditingService(null)
      await refetchServices()
      queryClient.invalidateQueries({ queryKey: ['services'] })
      const affected = response?.data?.affected_bundles
      if (affected && affected.length > 0) {
        const names = affected.map((b: { name: string }) => b.name).join(', ')
        addToast({
          type: 'warning',
          title: `Service disabled — ${affected.length} bundle(s) hidden from catalog`,
          message: names,
        })
        await refetchBundles()
      } else {
        addToast({ type: 'success', title: 'Service updated' })
      }
    },
  })

  const deleteServiceMutation = useMutation({
    mutationFn: (id: string) => servicesApi.delete(id),
    onError: (error: unknown) => {
      const axiosError = error as { response?: { data?: { detail?: string } } }
      addToast({ type: 'error', title: 'Failed to delete service', message: axiosError.response?.data?.detail || 'Unknown error' })
    },
    onSuccess: async () => {
      setDeleteServiceTarget(null)
      await refetchServices()
      queryClient.invalidateQueries({ queryKey: ['services'] })
      addToast({ type: 'success', title: 'Service deleted' })
    },
  })

  const uploadImageMutation = useMutation({
    mutationFn: ({ id, file }: { id: string; file: File }) =>
      servicesApi.uploadImage(id, file),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-services'] })
      addToast({ type: 'success', title: 'Image uploaded' })
    },
    onError: (err: any) => {
      addToast({ type: 'error', title: 'Failed to upload image', message: err.response?.data?.detail || err.message })
    },
  })

  const deleteImageMutation = useMutation({
    mutationFn: (id: string) => servicesApi.deleteImage(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-services'] })
    },
  })

  const importServicesMutation = useMutation({
    mutationFn: ({ file, updateExisting }: { file: File; updateExisting: boolean }) =>
      servicesApi.importJson(file, updateExisting),
    onSuccess: (res) => {
      setServiceImportResult(res.data)
      queryClient.invalidateQueries({ queryKey: ['admin-services'] })
      addToast({ type: 'success', title: 'Import complete' })
    },
    onError: (err: any) => {
      addToast({ type: 'error', title: 'Import failed', message: err.response?.data?.detail || err.message })
    },
  })

  const createBundleMutation = useMutation({
    mutationFn: (data: {
      name: string
      description: string
      discount_type: string
      discount_value: number
      service_items: Array<{ service_id: string; quantity?: number }>
      price_eu: number
      price_us: number
      price_kr?: number
      price_tw?: number
      image_url?: string
      starts_at?: string
      ends_at?: string
      max_purchases?: number
    }) => marketingApi.createBundle(data),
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
      addToast({ type: 'error', title: 'Failed to create bundle', message: err.response?.data?.detail || err.message })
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
      addToast({ type: 'error', title: 'Failed to update bundle', message: err.response?.data?.detail || err.message })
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
      const axiosError = error as { response?: { data?: { detail?: string } } }
      addToast({ type: 'error', title: 'Failed to delete bundle', message: axiosError.response?.data?.detail || 'Unknown error' })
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
      addToast({ type: 'error', title: 'Failed to upload image', message: err.response?.data?.detail || err.message })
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
      addToast({ type: 'error', title: 'Failed to create flash sale', message: flashSaleError(err) })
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
      addToast({ type: 'error', title: 'Failed to update flash sale', message: flashSaleError(err) })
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
      const axiosError = error as { response?: { data?: { detail?: string } } }
      addToast({ type: 'error', title: 'Failed to delete flash sale', message: axiosError.response?.data?.detail || 'Unknown error' })
    },
  })

  return {
    createServiceMutation,
    updateServiceMutation,
    deleteServiceMutation,
    uploadImageMutation,
    deleteImageMutation,
    importServicesMutation,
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
