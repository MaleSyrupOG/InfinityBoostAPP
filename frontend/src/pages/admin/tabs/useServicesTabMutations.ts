import { useMutation, useQueryClient } from '@tanstack/react-query'
import { servicesApi, CreateServiceData } from '../../../services/api'
import type { Toast } from '../../../components/admin/shared'
import { apiReason } from '../../../utils/apiError'
import { counted } from '../../../utils/format'

interface UseServicesTabMutationsParams {
  addToast: (toast: Omit<Toast, 'id'>) => void
  setIsCreatingService: (v: boolean) => void
  setEditingService: (v: any) => void
  setDeleteServiceTarget: (v: string | null) => void
  setServiceImportResult: (v: any) => void
  refetchServices: () => Promise<any>
}

export function useServicesTabMutations({
  addToast,
  setIsCreatingService,
  setEditingService,
  setDeleteServiceTarget,
  setServiceImportResult,
  refetchServices,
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
      addToast({ type: 'error', title: 'Failed to create service', message: apiReason(error, 'Unknown error') })
    },
  })

  const updateServiceMutation = useMutation({
    mutationFn: ({ id, data }: { id: string; data: Partial<CreateServiceData> }) =>
      servicesApi.update(id, data),
    onError: (error: unknown) => {
      addToast({ type: 'error', title: 'Failed to update service', message: apiReason(error, 'Unknown error') })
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
          title: `Service disabled — ${counted(affected.length, 'bundle')} hidden from catalog`,
          message: names,
        })
        queryClient.invalidateQueries({ queryKey: ['admin-bundles'] })
      } else {
        addToast({ type: 'success', title: 'Service updated' })
      }
    },
  })

  const deleteServiceMutation = useMutation({
    mutationFn: (id: string) => servicesApi.delete(id),
    onError: (error: unknown) => {
      addToast({ type: 'error', title: 'Failed to delete service', message: apiReason(error, 'Unknown error') })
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
      addToast({ type: 'error', title: 'Failed to upload image', message: apiReason(err, err.message) })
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
      addToast({ type: 'error', title: 'Import failed', message: apiReason(err, err.message) })
    },
  })

  return {
    createServiceMutation,
    updateServiceMutation,
    deleteServiceMutation,
    uploadImageMutation,
    deleteImageMutation,
    importServicesMutation,
  }
}
