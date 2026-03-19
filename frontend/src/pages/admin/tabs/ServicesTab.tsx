import { useState, useRef } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useAuth } from '../../../context/AuthContext'
import { servicesApi, marketingApi, gamesApi, Service, CreateServiceData, Game, FlashSale } from '../../../services/api'
import { SlidePanel, ConfirmAction, useToast } from '../../../components/admin/shared'
import CountdownTimer from '../../../components/CountdownTimer'

const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000'

const DEFAULT_CATEGORIES = [
  { value: 'MYTHIC_PLUS', label: 'Mythic+' },
  { value: 'RAID', label: 'Raids' },
  { value: 'PVP', label: 'PvP' },
  { value: 'LEVELING', label: 'Leveling' },
  { value: 'ACHIEVEMENT', label: 'Achievements' },
]

function getCategoryOptions(games: Game[], gameId: string | null | undefined) {
  if (!gameId) return DEFAULT_CATEGORIES
  const game = games.find(g => g.id === gameId)
  if (game?.categories && game.categories.length > 0) {
    return game.categories.map(c => ({
      value: c,
      label: c.replace(/_/g, ' ').replace(/\b\w/g, l => l.toUpperCase()),
    }))
  }
  return DEFAULT_CATEGORIES
}

function CardGridSkeleton({ count }: { count: number }) {
  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
      {[...Array(count)].map((_, i) => (
        <div key={i} className="bg-wow-accent rounded-lg p-4 animate-pulse">
          <div className="w-full h-32 bg-wow-accent/50 rounded mb-3" />
          <div className="flex items-start justify-between mb-2">
            <div className="flex-1">
              <div className="h-5 w-32 bg-wow-accent/50 rounded mb-1" />
              <div className="h-3 w-20 bg-wow-accent/30 rounded mb-1" />
              <div className="h-4 w-24 bg-wow-accent/40 rounded" />
            </div>
            <div className="h-5 w-14 bg-wow-accent/40 rounded" />
          </div>
          <div className="flex gap-2 mt-3">
            <div className="flex-1 h-6 bg-wow-accent/30 rounded" />
            <div className="flex-1 h-6 bg-wow-accent/30 rounded" />
            <div className="h-6 w-14 bg-wow-accent/30 rounded" />
          </div>
        </div>
      ))}
    </div>
  )
}

export default function ServicesTab() {
  const { user, isAuthenticated } = useAuth()
  const queryClient = useQueryClient()
  const { addToast } = useToast()
  const [editingService, setEditingService] = useState<Service | null>(null)
  const [isCreatingService, setIsCreatingService] = useState(false)
  const [showServiceImport, setShowServiceImport] = useState(false)
  const [serviceImportResult, setServiceImportResult] = useState<any>(null)
  const serviceImportRef = useRef<HTMLInputElement>(null)
  const [editingBundle, setEditingBundle] = useState<any>(null)
  const [isCreatingBundle, setIsCreatingBundle] = useState(false)
  const [deleteServiceTarget, setDeleteServiceTarget] = useState<string | null>(null)
  const [deleteBundleTarget, setDeleteBundleTarget] = useState<string | null>(null)
  const [gameFilter, setGameFilter] = useState<string>('all')
  const [bundleFormGameId, setBundleFormGameId] = useState<string>('')
  const [editingFlashSale, setEditingFlashSale] = useState<FlashSale | null>(null)
  const [isCreatingFlashSale, setIsCreatingFlashSale] = useState(false)
  const [deleteFlashSaleTarget, setDeleteFlashSaleTarget] = useState<string | null>(null)

  const { data: gamesData } = useQuery({
    queryKey: ['admin-games-list'],
    queryFn: () => gamesApi.listAll(),
    enabled: isAuthenticated && user?.role === 'admin',
    staleTime: 30_000,
  })

  const { data: servicesData, isLoading: servicesLoading, refetch: refetchServices } = useQuery({
    queryKey: ['admin-services'],
    queryFn: () => servicesApi.listAll(),
    enabled: isAuthenticated && user?.role === 'admin',
    staleTime: 30_000,
  })

  const { data: bundlesData, isLoading: bundlesLoading, refetch: refetchBundles } = useQuery({
    queryKey: ['admin-bundles'],
    queryFn: () => marketingApi.getAllBundles(),
    enabled: isAuthenticated && user?.role === 'admin',
    staleTime: 30_000,
  })

  const { data: flashSalesData, isLoading: flashSalesLoading, refetch: refetchFlashSales } = useQuery({
    queryKey: ['admin-flash-sales'],
    queryFn: () => marketingApi.getAllFlashSales(),
    enabled: isAuthenticated && user?.role === 'admin',
    staleTime: 30_000,
  })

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
      // Show affected bundles warning if service was disabled
      const affected = response?.data?.affected_bundles
      if (affected && affected.length > 0) {
        const names = affected.map((b: { name: string }) => b.name).join(', ')
        addToast({
          type: 'warning',
          title: `Service disabled — ${affected.length} bundle(s) hidden from catalog`,
          message: names,
        })
        // Refetch bundles to reflect changes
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
      const detail = err.response?.data?.detail
      const message = typeof detail === 'object' ? detail.message : detail || err.message
      addToast({ type: 'error', title: 'Failed to create flash sale', message })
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
      const detail = err.response?.data?.detail
      const message = typeof detail === 'object' ? detail.message : detail || err.message
      addToast({ type: 'error', title: 'Failed to update flash sale', message })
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

  const handleExportServices = async () => {
    try {
      const response = await servicesApi.exportJson()
      const data = response.data
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `services_export_${new Date().toISOString().split('T')[0]}.json`
      a.click()
      URL.revokeObjectURL(url)
      addToast({ type: 'success', title: 'Services exported' })
    } catch (err: any) {
      addToast({ type: 'error', title: 'Export failed', message: err.response?.data?.detail || err.message })
    }
  }

  const handleServiceImportFile = (e: React.ChangeEvent<HTMLInputElement>, updateExisting: boolean) => {
    const file = e.target.files?.[0]
    if (file) {
      importServicesMutation.mutate({ file, updateExisting })
    }
  }

  const handleImageUpload = (serviceId: string, file: File) => {
    uploadImageMutation.mutate({ id: serviceId, file })
  }

  const allServices: Service[] = servicesData?.data || []
  const services = gameFilter === 'all'
    ? allServices
    : gameFilter === 'unassigned'
      ? allServices.filter(s => !s.game_id)
      : allServices.filter(s => s.game_id === gameFilter)
  const availableGames: Game[] = gamesData?.data || []
  const allBundles = bundlesData?.data?.bundles || []
  const bundles = gameFilter === 'all'
    ? allBundles
    : gameFilter === 'unassigned'
      ? allBundles.filter((b: any) => !b.game_id)
      : allBundles.filter((b: any) => b.game_id === gameFilter)

  const flashSales: FlashSale[] = flashSalesData?.data?.flash_sales || []

  const isServiceFormOpen = isCreatingService || !!editingService
  const isBundleFormOpen = isCreatingBundle || !!editingBundle
  const isFlashSaleFormOpen = isCreatingFlashSale || !!editingFlashSale

  return (
    <>
      <div className="card p-4 sm:p-6">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
          <div className="flex items-center gap-3">
            <h2 className="text-lg sm:text-xl font-bold">Services</h2>
            <select
              value={gameFilter}
              onChange={(e) => setGameFilter(e.target.value)}
              className="select text-sm py-1"
            >
              <option value="all">All Games</option>
              <option value="unassigned">Unassigned</option>
              {availableGames.map(g => (
                <option key={g.id} value={g.id}>
                  {g.name}{g.subtitle ? ` - ${g.subtitle}` : ''}
                </option>
              ))}
            </select>
          </div>
          <div className="flex flex-wrap gap-2">
            <button
              onClick={() => setShowServiceImport(true)}
              className="btn-secondary text-sm"
            >
              Import JSON
            </button>
            <button
              onClick={handleExportServices}
              className="btn-secondary text-sm"
            >
              Export JSON
            </button>
            <button
              onClick={() => setIsCreatingService(true)}
              className="btn-primary"
            >
              + Add Service
            </button>
          </div>
        </div>

        {servicesLoading ? (
          <CardGridSkeleton count={3} />
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
            {services.map((service) => (
              <div
                key={service.id}
                className="bg-wow-accent rounded-lg p-4 relative"
              >
                {/* Service Image */}
                <div className="relative mb-3">
                  {service.image_url ? (
                    <div className="relative">
                      <img
                        src={`${API_URL}${service.image_url}`}
                        alt={service.name}
                        className="w-full h-32 object-cover rounded"
                        onError={(e) => {
                          const img = e.currentTarget
                          img.style.display = 'none'
                          const fallback = img.nextElementSibling as HTMLElement | null
                          if (fallback) fallback.style.display = 'flex'
                        }}
                      />
                      {/* Fallback shown when image fails to load */}
                      <label
                        className="items-center justify-center w-full h-32 bg-wow-accent/50 rounded cursor-pointer hover:bg-wow-accent/70 transition-colors flex-col"
                        style={{ display: 'none' }}
                      >
                        <div className="text-gray-400 text-center">
                          <div className="text-lg">Re-upload</div>
                          <div className="text-xs">Image not found</div>
                        </div>
                        <input
                          type="file"
                          accept="image/*"
                          className="hidden"
                          onChange={(e) => {
                            const file = e.target.files?.[0]
                            if (file) handleImageUpload(service.id, file)
                            e.target.value = ''
                          }}
                        />
                      </label>
                      <div className="absolute top-1 right-1 flex gap-1">
                        <label className="bg-blue-600 hover:bg-blue-700 text-white p-1 rounded text-xs cursor-pointer">
                          Replace
                          <input
                            type="file"
                            accept="image/*"
                            className="hidden"
                            onChange={(e) => {
                              const file = e.target.files?.[0]
                              if (file) handleImageUpload(service.id, file)
                              e.target.value = ''
                            }}
                          />
                        </label>
                        <button
                          onClick={() => deleteImageMutation.mutate(service.id)}
                          className="bg-red-600 hover:bg-red-700 text-white p-1 rounded text-xs"
                        >
                          X
                        </button>
                      </div>
                    </div>
                  ) : (
                    <label className="flex items-center justify-center w-full h-32 border-2 border-dashed border-gray-600 rounded cursor-pointer hover:border-wow-gold transition-colors">
                      <div className="text-center text-gray-400">
                        <div className="text-2xl mb-1">+</div>
                        <div className="text-xs">Upload Image</div>
                      </div>
                      <input
                        type="file"
                        accept="image/*"
                        className="hidden"
                        onChange={(e) => {
                          const file = e.target.files?.[0]
                          if (file) handleImageUpload(service.id, file)
                        }}
                      />
                    </label>
                  )}
                </div>

                {/* Service Info */}
                <div className="flex items-start justify-between">
                  <div className="flex-1">
                    <h3 className="font-bold">{service.name}</h3>
                    <p className="text-sm text-gray-400">
                      {getCategoryOptions(availableGames, service.game_id).find(c => c.value === service.category)?.label || service.category}
                    </p>
                    {service.game && (
                      <p className="text-xs text-purple-400 mt-0.5">
                        {service.game.name}{service.game.subtitle ? ` - ${service.game.subtitle}` : ''}
                      </p>
                    )}
                    <p className="text-wow-gold text-sm mt-1">
                      {[
                        service.price_eu > 0 && `EU: ${service.price_eu.toLocaleString()}g`,
                        service.price_us > 0 && `US: ${service.price_us.toLocaleString()}g`,
                        service.price_kr > 0 && `KR: ${service.price_kr.toLocaleString()}g`,
                        service.price_tw > 0 && `TW: ${service.price_tw.toLocaleString()}g`,
                      ].filter(Boolean).join(' | ')}
                    </p>
                  </div>
                  <div className="flex flex-col gap-1">
                    <span className={`text-xs px-2 py-1 rounded ${service.is_active ? 'bg-green-500/20 text-green-400' : 'bg-red-500/20 text-red-400'}`}>
                      {service.is_active ? 'Active' : 'Inactive'}
                    </span>
                    {service.default_boosters_required > 1 && (
                      <span className="text-xs px-2 py-1 rounded bg-purple-500/20 text-purple-400">
                        {service.default_boosters_required} boosters
                      </span>
                    )}
                  </div>
                </div>

                {/* Actions */}
                <div className="flex gap-2 mt-3">
                  <button
                    type="button"
                    onClick={() => setEditingService(service)}
                    className="flex-1 text-xs bg-blue-600 hover:bg-blue-700 px-2 py-1 rounded"
                  >
                    Edit
                  </button>
                  <button
                    type="button"
                    onClick={() => updateServiceMutation.mutate({
                      id: service.id,
                      data: { is_active: !service.is_active }
                    })}
                    className="flex-1 text-xs bg-yellow-600 hover:bg-yellow-700 px-2 py-1 rounded"
                  >
                    {service.is_active ? 'Disable' : 'Enable'}
                  </button>
                  <button
                    type="button"
                    onClick={() => setDeleteServiceTarget(service.id)}
                    className="text-xs bg-red-600 hover:bg-red-700 px-2 py-1 rounded"
                  >
                    Delete
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}

        {/* Bundles Section */}
        <div className="mt-8">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
            <h2 className="text-lg sm:text-xl font-bold">Bundles</h2>
            <button
              onClick={() => { setBundleFormGameId(''); setIsCreatingBundle(true) }}
              className="btn-primary"
            >
              + Add Bundle
            </button>
          </div>

          {bundlesLoading ? (
            <CardGridSkeleton count={2} />
          ) : bundles.length === 0 ? (
            <div className="text-center py-8 text-gray-400">No bundles created yet</div>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
              {bundles.map((bundle: any) => (
                <div
                  key={bundle.id}
                  className="bg-wow-accent rounded-lg p-4 relative"
                >
                  {bundle.image_url && (
                    <div className="mb-3">
                      <img
                        src={bundle.image_url.startsWith('http') ? bundle.image_url : `${API_URL}${bundle.image_url}`}
                        alt={bundle.name}
                        className="w-full h-32 object-cover rounded"
                      />
                    </div>
                  )}
                  <div className="flex items-start justify-between">
                    <div className="flex-1">
                      <h3 className="font-bold">{bundle.name}</h3>
                      <p className="text-sm text-gray-400 line-clamp-2">{bundle.description}</p>
                      {bundle.game_id && (() => {
                        const game = availableGames.find(g => g.id === bundle.game_id)
                        return game ? (
                          <p className="text-xs text-purple-400 mt-0.5">
                            {game.name}{game.subtitle ? ` - ${game.subtitle}` : ''}
                          </p>
                        ) : null
                      })()}
                      <p className="text-wow-gold text-sm mt-1">
                        {[
                          bundle.price_eu > 0 && `EU: ${bundle.price_eu.toLocaleString()}g`,
                          bundle.price_us > 0 && `US: ${bundle.price_us.toLocaleString()}g`,
                          bundle.price_kr > 0 && `KR: ${bundle.price_kr.toLocaleString()}g`,
                          bundle.price_tw > 0 && `TW: ${bundle.price_tw.toLocaleString()}g`,
                        ].filter(Boolean).join(' | ')}
                      </p>
                      <p className="text-xs text-gray-500 mt-1">
                        {bundle.discount_type === 'percentage' ? `${bundle.discount_value}% off` : `${bundle.discount_value}g off`}
                      </p>
                      <p className="text-xs text-gray-500">
                        {bundle.items?.length || 0} services included
                      </p>
                    </div>
                    <div className="flex flex-col gap-1">
                      <span className={`text-xs px-2 py-1 rounded ${bundle.is_active ? 'bg-green-500/20 text-green-400' : 'bg-red-500/20 text-red-400'}`}>
                        {bundle.is_active ? 'Active' : 'Inactive'}
                      </span>
                      {bundle.times_purchased > 0 && (
                        <span className="text-xs text-gray-400">
                          {bundle.times_purchased} sold
                        </span>
                      )}
                    </div>
                  </div>
                  <div className="flex gap-2 mt-3">
                    <button
                      onClick={() => { setBundleFormGameId(bundle.game_id || ''); setEditingBundle(bundle) }}
                      className="flex-1 text-xs bg-blue-600 hover:bg-blue-700 px-2 py-1 rounded"
                    >
                      Edit
                    </button>
                    <button
                      onClick={() => updateBundleMutation.mutate({
                        id: bundle.id,
                        data: { is_active: !bundle.is_active }
                      })}
                      className="flex-1 text-xs bg-yellow-600 hover:bg-yellow-700 px-2 py-1 rounded"
                    >
                      {bundle.is_active ? 'Disable' : 'Enable'}
                    </button>
                    <button
                      onClick={() => setDeleteBundleTarget(bundle.id)}
                      className="text-xs bg-red-600 hover:bg-red-700 px-2 py-1 rounded"
                    >
                      Delete
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Flash Sales Section */}
        <div className="mt-8">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
            <h2 className="text-lg sm:text-xl font-bold">Flash Sales</h2>
            <button
              onClick={() => setIsCreatingFlashSale(true)}
              className="btn-primary"
            >
              + Add Flash Sale
            </button>
          </div>

          {flashSalesLoading ? (
            <CardGridSkeleton count={2} />
          ) : flashSales.length === 0 ? (
            <div className="text-center py-8 text-gray-400">No flash sales created yet</div>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
              {flashSales.map((sale) => {
                const now = new Date()
                const startsAt = new Date(sale.starts_at)
                const endsAt = new Date(sale.ends_at)
                const isActive = sale.is_active && startsAt <= now && endsAt > now
                const isUpcoming = sale.is_active && startsAt > now
                const isExpired = endsAt <= now

                return (
                  <div
                    key={sale.id}
                    className="bg-wow-accent rounded-lg p-4 relative"
                  >
                    <div className="flex items-start justify-between mb-2">
                      <div className="flex-1">
                        <h3 className="font-bold">{sale.name}</h3>
                        {sale.description && (
                          <p className="text-sm text-gray-400 line-clamp-2">{sale.description}</p>
                        )}
                        <p className="text-wow-gold text-sm mt-1">
                          {sale.discount_type === 'percentage' ? `${sale.discount_value}% off` : `${sale.discount_value.toLocaleString()}g off`}
                        </p>
                        <p className="text-xs text-gray-500 mt-0.5">
                          Applies to: {sale.applies_to === 'all' ? 'All services' : sale.applies_to === 'category' ? sale.category : `${sale.service_ids?.length || 0} services`}
                        </p>
                        {sale.times_used > 0 && (
                          <p className="text-xs text-gray-500">{sale.times_used} uses</p>
                        )}
                      </div>
                      <div className="flex flex-col gap-1 items-end">
                        <span className={`text-xs px-2 py-1 rounded ${
                          isActive ? 'bg-green-500/20 text-green-400' :
                          isUpcoming ? 'bg-blue-500/20 text-blue-400' :
                          isExpired ? 'bg-gray-500/20 text-gray-400' :
                          'bg-red-500/20 text-red-400'
                        }`}>
                          {isActive ? 'Active' : isUpcoming ? 'Upcoming' : isExpired ? 'Expired' : 'Inactive'}
                        </span>
                      </div>
                    </div>

                    {isActive && (
                      <div className="mb-2">
                        <span className="text-xs text-gray-400">Ends in: </span>
                        <CountdownTimer endTime={sale.ends_at} className="text-xs" />
                      </div>
                    )}

                    <div className="flex gap-2 mt-3">
                      <button
                        onClick={() => setEditingFlashSale(sale)}
                        className="flex-1 text-xs bg-blue-600 hover:bg-blue-700 px-2 py-1 rounded"
                      >
                        Edit
                      </button>
                      <button
                        onClick={() => updateFlashSaleMutation.mutate({
                          id: sale.id,
                          data: { is_active: !sale.is_active }
                        })}
                        className="flex-1 text-xs bg-yellow-600 hover:bg-yellow-700 px-2 py-1 rounded"
                      >
                        {sale.is_active ? 'Disable' : 'Enable'}
                      </button>
                      <button
                        onClick={() => setDeleteFlashSaleTarget(sale.id)}
                        className="text-xs bg-red-600 hover:bg-red-700 px-2 py-1 rounded"
                      >
                        Delete
                      </button>
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </div>
      </div>

      {/* Service Import SlidePanel */}
      <SlidePanel
        isOpen={showServiceImport}
        onClose={() => { setShowServiceImport(false); setServiceImportResult(null) }}
        title="Import Services"
        width="lg"
      >
        <div className="space-y-4">
          <div className="bg-wow-accent/20 rounded-lg p-4">
            <h4 className="font-medium mb-2">JSON Format</h4>
            <p className="text-sm text-gray-400 mb-2">
              Upload a JSON file with a &quot;services&quot; array. Each service should have:
            </p>
            <ul className="text-sm text-gray-400 list-disc list-inside space-y-1">
              <li><span className="text-white">name</span> - Service name (required)</li>
              <li><span className="text-white">category</span> - MYTHIC_PLUS, RAID, PVP, LEVELING, ACHIEVEMENT</li>
              <li><span className="text-white">description</span> - Service description</li>
              <li><span className="text-white">price_eu, price_us, price_kr, price_tw</span> - Prices in gold</li>
              <li><span className="text-white">options</span> - Array of service options (optional)</li>
            </ul>
            <button
              onClick={async () => {
                try {
                  const res = await servicesApi.getImportTemplate()
                  const blob = new Blob([JSON.stringify(res.data, null, 2)], { type: 'application/json' })
                  const url = URL.createObjectURL(blob)
                  const a = document.createElement('a')
                  a.href = url
                  a.download = 'services_template.json'
                  a.click()
                  URL.revokeObjectURL(url)
                } catch (err) {
                  console.error(err)
                }
              }}
              className="btn-secondary text-sm mt-3"
            >
              Download Template
            </button>
          </div>

          <div className="grid md:grid-cols-2 gap-4">
            <div>
              <h4 className="font-medium mb-2">Add New Services Only</h4>
              <div
                onClick={() => serviceImportRef.current?.click()}
                className="border-2 border-dashed border-gray-600 rounded-lg p-6 text-center cursor-pointer hover:border-wow-gold transition-colors"
              >
                <input
                  ref={serviceImportRef}
                  type="file"
                  accept=".json"
                  onChange={(e) => handleServiceImportFile(e, false)}
                  className="hidden"
                />
                <div className="text-3xl mb-2">&#128196;</div>
                <div className="text-gray-400 text-sm">Click to upload JSON</div>
                <div className="text-xs text-gray-500 mt-1">Skips existing services</div>
              </div>
            </div>
            <div>
              <h4 className="font-medium mb-2">Update Existing Services</h4>
              <div
                onClick={() => {
                  const input = document.createElement('input')
                  input.type = 'file'
                  input.accept = '.json'
                  input.onchange = (e) => handleServiceImportFile(e as any, true)
                  input.click()
                }}
                className="border-2 border-dashed border-yellow-600/50 rounded-lg p-6 text-center cursor-pointer hover:border-yellow-500 transition-colors"
              >
                <div className="text-3xl mb-2">&#128260;</div>
                <div className="text-yellow-400 text-sm">Click to upload JSON</div>
                <div className="text-xs text-gray-500 mt-1">Updates services with matching names</div>
              </div>
            </div>
          </div>

          {importServicesMutation.isPending && (
            <div className="text-center text-wow-gold py-4">Importing services...</div>
          )}

          {serviceImportResult && (
            <div className="bg-wow-accent/20 rounded-lg p-4">
              <h4 className="font-medium mb-2">Import Results</h4>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-sm mb-3">
                <div>
                  <div className="text-gray-400">Total</div>
                  <div className="text-white font-bold">{serviceImportResult.total}</div>
                </div>
                <div>
                  <div className="text-gray-400">Created</div>
                  <div className="text-green-400 font-bold">{serviceImportResult.created}</div>
                </div>
                <div>
                  <div className="text-gray-400">Updated</div>
                  <div className="text-blue-400 font-bold">{serviceImportResult.updated}</div>
                </div>
                <div>
                  <div className="text-gray-400">Skipped</div>
                  <div className="text-yellow-400 font-bold">{serviceImportResult.skipped}</div>
                </div>
              </div>
              {serviceImportResult.errors?.length > 0 && (
                <div>
                  <div className="text-sm text-red-400 mb-1">Errors:</div>
                  <div className="max-h-32 overflow-y-auto text-xs space-y-1">
                    {serviceImportResult.errors.map((err: any, i: number) => (
                      <div key={i} className="text-red-300">
                        {err.name}: {err.error}
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      </SlidePanel>

      {/* Create/Edit Service SlidePanel */}
      <SlidePanel
        isOpen={isServiceFormOpen}
        onClose={() => { setIsCreatingService(false); setEditingService(null) }}
        title={editingService ? 'Edit Service' : 'Create New Service'}
        width="lg"
      >
        <form
          onSubmit={(e) => {
            e.preventDefault()
            const form = e.target as HTMLFormElement
            const formData = new FormData(form)
            const gameIdValue = formData.get('game_id') as string
            const priceEu = parseInt(formData.get('price_eu') as string) || 0
            const priceUs = parseInt(formData.get('price_us') as string) || 0
            const priceKr = parseInt(formData.get('price_kr') as string) || 0
            const priceTw = parseInt(formData.get('price_tw') as string) || 0
            if (priceEu <= 0 && priceUs <= 0 && priceKr <= 0 && priceTw <= 0) {
              addToast({ type: 'error', title: 'At least one regional price must be greater than 0' })
              return
            }
            const estMinutesRaw = formData.get('estimated_minutes') as string
            const estMinutes = estMinutesRaw ? parseInt(estMinutesRaw) : null
            if (estMinutes !== null && estMinutes <= 0) {
              addToast({ type: 'error', title: 'Expected duration must be greater than 0' })
              return
            }
            const serviceData = {
              name: formData.get('name') as string,
              category: formData.get('category') as string,
              description: formData.get('description') as string,
              plain_description: (formData.get('plain_description') as string) || null,
              price_eu: priceEu,
              price_us: priceUs,
              price_kr: priceKr,
              price_tw: priceTw,
              is_active: (formData.get('is_active') as string) === 'true',
              sort_order: parseInt(formData.get('sort_order') as string) || 0,
              estimated_minutes: estMinutes,
              default_boosters_required: parseInt(formData.get('default_boosters_required') as string) || 1,
              game_id: gameIdValue && gameIdValue !== '' ? gameIdValue : null,
            }
            if (editingService) {
              updateServiceMutation.mutate({ id: editingService.id, data: serviceData })
            } else {
              createServiceMutation.mutate(serviceData)
            }
          }}
          className="space-y-4"
        >
          {/* Image Upload/Preview */}
          {editingService && (
            <div>
              <label className="block text-sm mb-1">Service Image</label>
              {editingService.image_url ? (
                <div className="relative">
                  <img
                    src={`${API_URL}${editingService.image_url}`}
                    alt={editingService.name}
                    className="w-full h-40 object-cover rounded"
                    onError={(e) => {
                      const img = e.currentTarget
                      img.style.display = 'none'
                      const fallback = img.nextElementSibling as HTMLElement | null
                      if (fallback) fallback.style.display = 'flex'
                    }}
                  />
                  <div
                    className="items-center justify-center w-full h-40 bg-wow-accent/50 rounded text-gray-400 flex-col"
                    style={{ display: 'none' }}
                  >
                    <div className="text-lg">Image not found</div>
                    <div className="text-xs">Upload a new one below</div>
                  </div>
                  <div className="flex gap-2 mt-2">
                    <label className="btn-secondary text-sm cursor-pointer flex-1 text-center">
                      Replace Image
                      <input
                        type="file"
                        accept="image/*"
                        className="hidden"
                        onChange={(e) => {
                          const file = e.target.files?.[0]
                          if (file) handleImageUpload(editingService.id, file)
                          e.target.value = ''
                        }}
                      />
                    </label>
                    <button
                      type="button"
                      onClick={() => deleteImageMutation.mutate(editingService.id)}
                      className="btn-secondary text-sm text-red-400 hover:text-red-300"
                    >
                      Remove
                    </button>
                  </div>
                </div>
              ) : (
                <label className="flex items-center justify-center w-full h-40 border-2 border-dashed border-gray-600 rounded cursor-pointer hover:border-wow-gold transition-colors">
                  <div className="text-center text-gray-400">
                    <div className="text-2xl mb-1">+</div>
                    <div className="text-xs">Upload Image</div>
                  </div>
                  <input
                    type="file"
                    accept="image/*"
                    className="hidden"
                    onChange={(e) => {
                      const file = e.target.files?.[0]
                      if (file) handleImageUpload(editingService.id, file)
                      e.target.value = ''
                    }}
                  />
                </label>
              )}
            </div>
          )}

          <div>
            <label className="block text-sm mb-1">Name</label>
            <input type="text" name="name" className="input" defaultValue={editingService?.name} required />
          </div>
          <div>
            <label className="block text-sm mb-1">Category</label>
            <select name="category" className="select" defaultValue={editingService?.category} required>
              {getCategoryOptions(availableGames, editingService?.game_id).map(opt => (
                <option key={opt.value} value={opt.value}>{opt.label}</option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-sm mb-1">Game</label>
            <select name="game_id" className="select" defaultValue={editingService?.game_id || ''}>
              <option value="">No game assigned</option>
              {availableGames.map(g => (
                <option key={g.id} value={g.id}>
                  {g.name}{g.subtitle ? ` - ${g.subtitle}` : ''}
                </option>
              ))}
            </select>
            <p className="text-xs text-gray-500 mt-1">Assign this service to a game for frontend grouping</p>
          </div>
          <div>
            <label className="block text-sm mb-1">Description</label>
            <textarea name="description" className="input" rows={3} defaultValue={editingService?.description} required />
          </div>
          <div>
            <label className="block text-sm mb-1">Customer-facing description (avoid WoW jargon)</label>
            <textarea name="plain_description" className="input" rows={2} defaultValue={editingService?.plain_description ?? ''} placeholder="Plain-language description for customers unfamiliar with boosting terms" />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-sm mb-1">Price EU (gold)</label>
              <input type="number" name="price_eu" className="input" defaultValue={editingService?.price_eu ?? 0} />
            </div>
            <div>
              <label className="block text-sm mb-1">Price US (gold)</label>
              <input type="number" name="price_us" className="input" defaultValue={editingService?.price_us ?? 0} />
            </div>
            <div>
              <label className="block text-sm mb-1">Price KR (gold)</label>
              <input type="number" name="price_kr" className="input" defaultValue={editingService?.price_kr ?? 0} />
            </div>
            <div>
              <label className="block text-sm mb-1">Price TW (gold)</label>
              <input type="number" name="price_tw" className="input" defaultValue={editingService?.price_tw ?? 0} />
            </div>
          </div>
          <div>
            <label className="block text-sm mb-1">Expected Duration (minutes)</label>
            <input type="number" name="estimated_minutes" className="input" min="1" defaultValue={editingService?.estimated_minutes ?? ''} placeholder="e.g. 60" />
            <p className="text-xs text-gray-500 mt-1">How long the service typically takes to complete</p>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-sm mb-1">Status</label>
              <select name="is_active" className="select" defaultValue={editingService ? (editingService.is_active ? 'true' : 'false') : 'true'}>
                <option value="true">Active</option>
                <option value="false">Inactive</option>
              </select>
            </div>
            <div>
              <label className="block text-sm mb-1">Sort Order</label>
              <input type="number" name="sort_order" className="input" defaultValue={editingService?.sort_order ?? 0} />
            </div>
          </div>
          <div>
            <label className="block text-sm mb-1">Required Boosters</label>
            <input type="number" name="default_boosters_required" className="input" defaultValue={editingService?.default_boosters_required ?? 1} min="1" max="40" />
            <p className="text-xs text-gray-500 mt-1">Number of boosters needed for this service (1 = solo, 5 = full party)</p>
          </div>
          <div className="flex space-x-3 pt-2">
            <button type="button" onClick={() => { setIsCreatingService(false); setEditingService(null) }} className="btn-secondary flex-1">
              Cancel
            </button>
            <button type="submit" className="btn-primary flex-1" disabled={createServiceMutation.isPending || updateServiceMutation.isPending}>
              {editingService ? 'Save Changes' : 'Create'}
            </button>
          </div>
        </form>
      </SlidePanel>

      {/* Create/Edit Bundle SlidePanel */}
      <SlidePanel
        isOpen={isBundleFormOpen}
        onClose={() => { setIsCreatingBundle(false); setEditingBundle(null) }}
        title={editingBundle ? 'Edit Bundle' : 'Create New Bundle'}
        width="xl"
      >
        <form
          onSubmit={(e) => {
            e.preventDefault()
            const form = e.target as HTMLFormElement
            const formData = new FormData(form)
            const selectedServices = (formData.getAll('service_ids') as string[]).map(id => ({
              service_id: id,
              quantity: 1
            }))
            const bundleData = {
              name: formData.get('name') as string,
              description: formData.get('description') as string,
              discount_type: formData.get('discount_type') as string,
              discount_value: parseInt(formData.get('discount_value') as string) || 0,
              service_items: selectedServices,
              price_eu: parseInt(formData.get('price_eu') as string) || 0,
              price_us: parseInt(formData.get('price_us') as string) || 0,
              price_kr: parseInt(formData.get('price_kr') as string) || 0,
              price_tw: parseInt(formData.get('price_tw') as string) || 0,
              max_purchases: parseInt(formData.get('max_purchases') as string) || undefined,
              game_id: bundleFormGameId || null,
            }
            if (editingBundle) {
              updateBundleMutation.mutate({
                id: editingBundle.id,
                data: {
                  ...bundleData,
                  is_active: (formData.get('is_active') as string) === 'true',
                }
              })
            } else {
              createBundleMutation.mutate(bundleData)
            }
          }}
          className="space-y-4"
        >
          <div>
            <label className="block text-sm mb-1">Bundle Name</label>
            <input type="text" name="name" className="input" defaultValue={editingBundle?.name} placeholder="e.g., Weekly M+ Pack" required />
          </div>
          <div>
            <label className="block text-sm mb-1">Description</label>
            <textarea name="description" className="input" rows={3} defaultValue={editingBundle?.description} placeholder="Describe what's included in this bundle" required />
          </div>
          {editingBundle && (
            <div>
              <label className="block text-sm mb-1">Image</label>
              {editingBundle.image_url ? (
                <div className="relative inline-block w-full">
                  <img
                    src={editingBundle.image_url.startsWith('http') ? editingBundle.image_url : `${API_URL}${editingBundle.image_url}`}
                    alt={editingBundle.name}
                    className="w-full h-32 object-cover rounded"
                  />
                  <button
                    type="button"
                    onClick={() => {
                      deleteBundleImageMutation.mutate(editingBundle.id)
                      setEditingBundle({ ...editingBundle, image_url: null })
                    }}
                    className="absolute top-2 right-2 bg-red-600 hover:bg-red-700 text-white px-2 py-1 rounded text-xs"
                  >
                    Remove
                  </button>
                </div>
              ) : (
                <label className="flex items-center justify-center w-full h-28 border-2 border-dashed border-gray-600 cursor-pointer hover:border-wow-gold transition-colors rounded bg-wow-card/30">
                  <div className="text-center text-gray-400">
                    <div className="text-2xl mb-1">+</div>
                    <div className="text-xs">{uploadBundleImageMutation.isPending ? 'Uploading...' : 'Upload Image'}</div>
                  </div>
                  <input
                    type="file"
                    accept="image/*"
                    className="hidden"
                    onChange={(e) => {
                      const file = e.target.files?.[0]
                      if (file) {
                        uploadBundleImageMutation.mutate({ id: editingBundle.id, file }, {
                          onSuccess: (res: any) => {
                            setEditingBundle({ ...editingBundle, image_url: res.data.image_url })
                          }
                        })
                      }
                    }}
                  />
                </label>
              )}
              <p className="text-xs text-gray-500 mt-1">Max 5 MB. JPEG, PNG, GIF, WebP. Save the bundle first, then upload an image.</p>
            </div>
          )}
          <div>
            <label className="block text-sm mb-1">Game</label>
            <select
              value={bundleFormGameId}
              onChange={(e) => setBundleFormGameId(e.target.value)}
              className="select"
            >
              <option value="">No game assigned</option>
              {availableGames.map(g => (
                <option key={g.id} value={g.id}>
                  {g.name}{g.subtitle ? ` - ${g.subtitle}` : ''}
                </option>
              ))}
            </select>
            <p className="text-xs text-gray-500 mt-1">Assign this bundle to a game. Filters the service list below.</p>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-sm mb-1">Discount Type</label>
              <select name="discount_type" className="select" defaultValue={editingBundle?.discount_type || 'percentage'} required>
                <option value="percentage">Percentage (%)</option>
                <option value="flat">Flat (gold)</option>
              </select>
            </div>
            <div>
              <label className="block text-sm mb-1">Discount Value</label>
              <input type="number" name="discount_value" className="input" defaultValue={editingBundle?.discount_value} placeholder="e.g., 10" required />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-sm mb-1">Price EU (gold)</label>
              <input type="number" name="price_eu" className="input" defaultValue={editingBundle?.price_eu ?? 0} required />
            </div>
            <div>
              <label className="block text-sm mb-1">Price US (gold)</label>
              <input type="number" name="price_us" className="input" defaultValue={editingBundle?.price_us ?? 0} required />
            </div>
            <div>
              <label className="block text-sm mb-1">Price KR (gold)</label>
              <input type="number" name="price_kr" className="input" defaultValue={editingBundle?.price_kr} />
            </div>
            <div>
              <label className="block text-sm mb-1">Price TW (gold)</label>
              <input type="number" name="price_tw" className="input" defaultValue={editingBundle?.price_tw} />
            </div>
          </div>
          {editingBundle && (
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-sm mb-1">Status</label>
                <select name="is_active" className="select" defaultValue={editingBundle.is_active ? 'true' : 'false'}>
                  <option value="true">Active</option>
                  <option value="false">Inactive</option>
                </select>
              </div>
              <div>
                <label className="block text-sm mb-1">Max Purchases (0 = unlimited)</label>
                <input type="number" name="max_purchases" className="input" defaultValue={editingBundle.max_purchases || 0} />
              </div>
            </div>
          )}
          {!editingBundle && (
            <div>
              <label className="block text-sm mb-1">Max Purchases (optional, leave 0 for unlimited)</label>
              <input type="number" name="max_purchases" className="input" defaultValue="0" />
            </div>
          )}
          {/* Price validation hint */}
          <div className="text-xs text-gray-500 bg-wow-accent/20 rounded p-2">
            Tip: Bundle price should be less than the sum of included service prices to offer a real discount.
            The backend will warn if bundle price is not a discount for any region.
          </div>
          <div>
            <label className="block text-sm mb-1">Included Services</label>
            <div className="bg-wow-accent rounded p-3 max-h-64 overflow-y-auto">
              {(() => {
                const activeServices = allServices.filter(s => s.is_active)
                const filteredServices = bundleFormGameId
                  ? activeServices.filter(s => s.game_id === bundleFormGameId)
                  : activeServices
                if (filteredServices.length === 0) {
                  return <p className="text-gray-400 text-sm">No services available{bundleFormGameId ? ' for this game' : ''}</p>
                }
                const gameGroups = new Map<string, Service[]>()
                for (const s of filteredServices) {
                  const gameLabel = s.game
                    ? `${s.game.name}${s.game.subtitle ? ` - ${s.game.subtitle}` : ''}`
                    : 'Unassigned'
                  if (!gameGroups.has(gameLabel)) gameGroups.set(gameLabel, [])
                  gameGroups.get(gameLabel)!.push(s)
                }
                const groups = Array.from(gameGroups.entries())
                if (groups.length === 1) {
                  return groups[0][1].map(service => (
                    <label key={service.id} className="flex items-center gap-2 py-1 cursor-pointer hover:bg-wow-card/50 px-2 rounded">
                      <input
                        type="checkbox"
                        name="service_ids"
                        value={service.id}
                        defaultChecked={editingBundle?.items?.some((item: any) => item.service_id === service.id)}
                        className="rounded"
                      />
                      <span>{service.name}</span>
                      <span className="text-wow-gold text-sm">
                        {[
                          service.price_eu > 0 && `EU: ${service.price_eu.toLocaleString()}g`,
                          service.price_us > 0 && `US: ${service.price_us.toLocaleString()}g`,
                          service.price_kr > 0 && `KR: ${service.price_kr.toLocaleString()}g`,
                          service.price_tw > 0 && `TW: ${service.price_tw.toLocaleString()}g`,
                        ].filter(Boolean).join(' | ')}
                      </span>
                    </label>
                  ))
                }
                return groups.map(([gameLabel, gameServices]) => (
                  <div key={gameLabel} className="mb-2">
                    <div className="text-xs font-semibold text-purple-400 uppercase tracking-wider px-2 py-1 border-b border-gray-700 mb-1">
                      {gameLabel}
                    </div>
                    {gameServices.map(service => (
                      <label key={service.id} className="flex items-center gap-2 py-1 cursor-pointer hover:bg-wow-card/50 px-2 rounded">
                        <input
                          type="checkbox"
                          name="service_ids"
                          value={service.id}
                          defaultChecked={editingBundle?.items?.some((item: any) => item.service_id === service.id)}
                          className="rounded"
                        />
                        <span>{service.name}</span>
                        <span className="text-wow-gold text-sm">
                          {[
                            service.price_eu > 0 && `EU: ${service.price_eu.toLocaleString()}g`,
                            service.price_us > 0 && `US: ${service.price_us.toLocaleString()}g`,
                            service.price_kr > 0 && `KR: ${service.price_kr.toLocaleString()}g`,
                            service.price_tw > 0 && `TW: ${service.price_tw.toLocaleString()}g`,
                          ].filter(Boolean).join(' | ')}
                        </span>
                      </label>
                    ))}
                  </div>
                ))
              })()}
            </div>
          </div>
          <div className="flex space-x-3 pt-2">
            <button type="button" onClick={() => { setIsCreatingBundle(false); setEditingBundle(null) }} className="btn-secondary flex-1">
              Cancel
            </button>
            <button type="submit" disabled={createBundleMutation.isPending || updateBundleMutation.isPending} className="btn-primary flex-1">
              {editingBundle
                ? (updateBundleMutation.isPending ? 'Saving...' : 'Save Changes')
                : (createBundleMutation.isPending ? 'Creating...' : 'Create Bundle')
              }
            </button>
          </div>
        </form>
      </SlidePanel>

      {/* Delete Service Confirmation */}
      <ConfirmAction
        isOpen={!!deleteServiceTarget}
        onCancel={() => setDeleteServiceTarget(null)}
        onConfirm={() => {
          if (deleteServiceTarget) deleteServiceMutation.mutate(deleteServiceTarget)
        }}
        title="Delete Service"
        message="Are you sure you want to delete this service? This action cannot be undone."
        confirmLabel="Delete"
        variant="danger"
        requireConfirmText="DELETE"
        isPending={deleteServiceMutation.isPending}
      />

      {/* Delete Bundle Confirmation */}
      <ConfirmAction
        isOpen={!!deleteBundleTarget}
        onCancel={() => setDeleteBundleTarget(null)}
        onConfirm={() => {
          if (deleteBundleTarget) deleteBundleMutation.mutate(deleteBundleTarget)
        }}
        title="Delete Bundle"
        message="Are you sure you want to delete this bundle? This action cannot be undone."
        confirmLabel="Delete"
        variant="danger"
        requireConfirmText="DELETE"
        isPending={deleteBundleMutation.isPending}
      />

      {/* Create/Edit Flash Sale SlidePanel */}
      <SlidePanel
        isOpen={isFlashSaleFormOpen}
        onClose={() => { setIsCreatingFlashSale(false); setEditingFlashSale(null) }}
        title={editingFlashSale ? 'Edit Flash Sale' : 'Create Flash Sale'}
        width="lg"
      >
        <form
          onSubmit={(e) => {
            e.preventDefault()
            const form = e.target as HTMLFormElement
            const formData = new FormData(form)

            const startsAtLocal = formData.get('starts_at') as string
            const endsAtLocal = formData.get('ends_at') as string
            if (!startsAtLocal || !endsAtLocal) {
              addToast({ type: 'error', title: 'Start and end times are required' })
              return
            }
            const startsAt = new Date(startsAtLocal).toISOString()
            const endsAt = new Date(endsAtLocal).toISOString()
            if (new Date(endsAt) <= new Date(startsAt)) {
              addToast({ type: 'error', title: 'End time must be after start time' })
              return
            }

            const discountValue = parseFloat(formData.get('discount_value') as string) || 0
            if (discountValue <= 0) {
              addToast({ type: 'error', title: 'Discount value must be greater than 0' })
              return
            }

            const appliesTo = formData.get('applies_to') as string
            const category = appliesTo === 'category' ? formData.get('category') as string : undefined
            const serviceIds = appliesTo === 'services'
              ? (formData.getAll('service_ids') as string[])
              : undefined

            if (appliesTo === 'category' && !category) {
              addToast({ type: 'error', title: 'Select a category for category-scoped sale' })
              return
            }
            if (appliesTo === 'services' && (!serviceIds || serviceIds.length === 0)) {
              addToast({ type: 'error', title: 'Select at least one service for service-scoped sale' })
              return
            }

            const maxUses = parseInt(formData.get('max_uses') as string) || undefined
            const showOnHomepage = (formData.get('show_on_homepage') as string) === 'true'
            const homepagePriority = showOnHomepage ? (parseInt(formData.get('homepage_priority') as string) || 0) : undefined

            if (editingFlashSale) {
              updateFlashSaleMutation.mutate({
                id: editingFlashSale.id,
                data: {
                  name: formData.get('name') as string,
                  description: (formData.get('description') as string) || undefined,
                  banner_image_url: (formData.get('banner_image_url') as string) || undefined,
                  discount_type: formData.get('discount_type') as string,
                  discount_value: discountValue,
                  applies_to: appliesTo,
                  category,
                  service_ids: serviceIds,
                  starts_at: startsAt,
                  ends_at: endsAt,
                  is_active: (formData.get('is_active') as string) === 'true',
                  max_uses: maxUses,
                  show_on_homepage: showOnHomepage,
                  homepage_priority: homepagePriority,
                },
              })
            } else {
              createFlashSaleMutation.mutate({
                name: formData.get('name') as string,
                description: (formData.get('description') as string) || undefined,
                banner_image_url: (formData.get('banner_image_url') as string) || undefined,
                discount_type: formData.get('discount_type') as string,
                discount_value: discountValue,
                applies_to: appliesTo,
                category,
                service_ids: serviceIds,
                starts_at: startsAt,
                ends_at: endsAt,
                max_uses: maxUses,
                show_on_homepage: showOnHomepage,
                homepage_priority: homepagePriority,
              })
            }
          }}
          className="space-y-4"
        >
          <div>
            <label className="block text-sm mb-1">Sale Name</label>
            <input type="text" name="name" className="input" defaultValue={editingFlashSale?.name} placeholder="e.g., Weekend M+ Sale" required />
          </div>
          <div>
            <label className="block text-sm mb-1">Description (optional)</label>
            <textarea name="description" className="input" rows={2} defaultValue={editingFlashSale?.description || ''} placeholder="Short description shown on the banner" />
          </div>
          <div>
            <label className="block text-sm mb-1">Banner Image URL (optional)</label>
            <input type="text" name="banner_image_url" className="input" defaultValue={editingFlashSale?.banner_image_url || ''} placeholder="https://example.com/banner.jpg" />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-sm mb-1">Discount Type</label>
              <select name="discount_type" className="select" defaultValue={editingFlashSale?.discount_type || 'percentage'} required>
                <option value="percentage">Percentage (%)</option>
                <option value="flat">Flat (gold)</option>
              </select>
            </div>
            <div>
              <label className="block text-sm mb-1">Discount Value</label>
              <input type="number" name="discount_value" className="input" defaultValue={editingFlashSale?.discount_value} placeholder="e.g., 15" required />
            </div>
          </div>
          <div>
            <label className="block text-sm mb-1">Applies To</label>
            <select name="applies_to" className="select" defaultValue={editingFlashSale?.applies_to || 'all'} required
              onChange={(e) => {
                const form = e.target.form
                if (!form) return
                const catField = form.querySelector('[data-field="category-field"]') as HTMLElement
                const svcField = form.querySelector('[data-field="services-field"]') as HTMLElement
                if (catField) catField.style.display = e.target.value === 'category' ? '' : 'none'
                if (svcField) svcField.style.display = e.target.value === 'services' ? '' : 'none'
              }}
            >
              <option value="all">All Services</option>
              <option value="category">Specific Category</option>
              <option value="services">Specific Services</option>
            </select>
          </div>
          <div data-field="category-field" style={{ display: (editingFlashSale?.applies_to === 'category') ? '' : 'none' }}>
            <label className="block text-sm mb-1">Category</label>
            <select name="category" className="select" defaultValue={editingFlashSale?.category || ''}>
              <option value="">Select category...</option>
              {DEFAULT_CATEGORIES.map(opt => (
                <option key={opt.value} value={opt.value}>{opt.label}</option>
              ))}
            </select>
          </div>
          <div data-field="services-field" style={{ display: (editingFlashSale?.applies_to === 'services') ? '' : 'none' }}>
            <label className="block text-sm mb-1">Select Services</label>
            <div className="bg-wow-accent rounded p-3 max-h-48 overflow-y-auto">
              {allServices.filter(s => s.is_active).length === 0 ? (
                <p className="text-gray-400 text-sm">No active services available</p>
              ) : (
                allServices.filter(s => s.is_active).map(service => (
                  <label key={service.id} className="flex items-center gap-2 py-1 cursor-pointer hover:bg-wow-card/50 px-2 rounded">
                    <input
                      type="checkbox"
                      name="service_ids"
                      value={service.id}
                      defaultChecked={editingFlashSale?.service_ids?.includes(service.id)}
                      className="rounded"
                    />
                    <span>{service.name}</span>
                    <span className="text-gray-400 text-sm">({service.category})</span>
                  </label>
                ))
              )}
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-sm mb-1">Start Time</label>
              <input
                type="datetime-local"
                name="starts_at"
                className="input"
                defaultValue={editingFlashSale ? editingFlashSale.starts_at.slice(0, 16) : ''}
                required
              />
            </div>
            <div>
              <label className="block text-sm mb-1">End Time</label>
              <input
                type="datetime-local"
                name="ends_at"
                className="input"
                defaultValue={editingFlashSale ? editingFlashSale.ends_at.slice(0, 16) : ''}
                required
              />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-sm mb-1">Max Uses (0 = unlimited)</label>
              <input type="number" name="max_uses" className="input" defaultValue={0} min={0} />
            </div>
            <div>
              <label className="block text-sm mb-1">Show on Homepage</label>
              <select name="show_on_homepage" className="select" defaultValue="true"
                onChange={(e) => {
                  const form = e.target.form
                  if (!form) return
                  const prioField = form.querySelector('[data-field="priority-field"]') as HTMLElement
                  if (prioField) prioField.style.display = e.target.value === 'true' ? '' : 'none'
                }}
              >
                <option value="true">Yes</option>
                <option value="false">No</option>
              </select>
            </div>
          </div>
          <div data-field="priority-field">
            <label className="block text-sm mb-1">Homepage Priority (higher = shown first)</label>
            <input type="number" name="homepage_priority" className="input" defaultValue={0} />
          </div>
          {editingFlashSale && (
            <div>
              <label className="block text-sm mb-1">Status</label>
              <select name="is_active" className="select" defaultValue={editingFlashSale.is_active ? 'true' : 'false'}>
                <option value="true">Active</option>
                <option value="false">Inactive</option>
              </select>
            </div>
          )}
          <div className="text-xs text-gray-500 bg-wow-accent/20 rounded p-2">
            Overlapping flash sales with the same scope will be rejected. Reduce scope or adjust timing to avoid conflicts.
          </div>
          <div className="flex space-x-3 pt-2">
            <button type="button" onClick={() => { setIsCreatingFlashSale(false); setEditingFlashSale(null) }} className="btn-secondary flex-1">
              Cancel
            </button>
            <button type="submit" disabled={createFlashSaleMutation.isPending || updateFlashSaleMutation.isPending} className="btn-primary flex-1">
              {editingFlashSale
                ? (updateFlashSaleMutation.isPending ? 'Saving...' : 'Save Changes')
                : (createFlashSaleMutation.isPending ? 'Creating...' : 'Create Flash Sale')
              }
            </button>
          </div>
        </form>
      </SlidePanel>

      {/* Delete Flash Sale Confirmation */}
      <ConfirmAction
        isOpen={!!deleteFlashSaleTarget}
        onCancel={() => setDeleteFlashSaleTarget(null)}
        onConfirm={() => {
          if (deleteFlashSaleTarget) deleteFlashSaleMutation.mutate(deleteFlashSaleTarget)
        }}
        title="Delete Flash Sale"
        message="Are you sure you want to delete this flash sale? This action cannot be undone."
        confirmLabel="Delete"
        variant="danger"
        requireConfirmText="DELETE"
        isPending={deleteFlashSaleMutation.isPending}
      />
    </>
  )
}
