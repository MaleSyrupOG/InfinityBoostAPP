import { useMutation, useQueryClient } from '@tanstack/react-query'
import { servicesApi, CreateServiceData } from '../../../services/api'
import type { Toast } from '../../../components/admin/shared'
import { apiReason } from '../../../utils/apiError'
import { counted } from '../../../utils/format'
import { whatWasDone } from './CatalogButtons'

interface UseServicesTabMutationsParams {
  addToast: (toast: Omit<Toast, 'id'>) => void
  setIsCreatingService: (v: boolean) => void
  setEditingService: (v: any) => void
  setDeleteServiceTarget: (v: null) => void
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
      addToast({ type: 'error', title: 'Failed to create the service', message: apiReason(error, 'Try again.') })
    },
  })

  const updateServiceMutation = useMutation({
    mutationFn: ({ id, data }: { id: string; data: Partial<CreateServiceData> }) =>
      servicesApi.update(id, data),
    onError: (error: unknown) => {
      addToast({ type: 'error', title: 'Failed to update the service', message: apiReason(error, 'Try again.') })
    },
    onSuccess: async (response, { data }) => {
      setEditingService(null)
      await refetchServices()
      queryClient.invalidateQueries({ queryKey: ['services'] })
      const affected = response?.data?.affected_bundles
      if (affected && affected.length > 0) {
        const names = affected.map((b: { name: string }) => b.name).join(', ')
        addToast({
          type: 'warning', title: 'Service turned off',
          message: `${counted(affected.length, 'bundle has it, and is', 'bundles have it, and are')} not in the shop meanwhile: ${names}.`,
        })
        queryClient.invalidateQueries({ queryKey: ['admin-bundles'] })
      } else {
        addToast({ type: 'success', title: whatWasDone('Service', data) })
      }
    },
  })

  const deleteServiceMutation = useMutation({
    mutationFn: (id: string) => servicesApi.delete(id),
    onError: (error: unknown) => {
      addToast({ type: 'error', title: 'Failed to delete the service', message: apiReason(error, 'Try again.') })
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
      addToast({ type: 'error', title: 'Failed to upload the image', message: apiReason(err, 'Try again.') })
    },
  })

  const deleteImageMutation = useMutation({
    mutationFn: (id: string) => servicesApi.deleteImage(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-services'] })
      addToast({ type: 'success', title: 'Image removed' })
    },
    onError: (error: unknown) => {
      addToast({ type: 'error', title: 'Failed to remove the image', message: apiReason(error, 'Try again.') })
    },
  })

  const importServicesMutation = useMutation({
    mutationFn: ({ file, updateExisting }: { file: File; updateExisting: boolean }) =>
      servicesApi.importJson(file, updateExisting),
    onSuccess: (res) => {
      setServiceImportResult(res.data)
      queryClient.invalidateQueries({ queryKey: ['admin-services'] })
      addToast({ type: 'success', title: 'Services imported' })
    },
    onError: (err: any) => {
      addToast({ type: 'error', title: 'Failed to import the services', message: apiReason(err, err.message) })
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
