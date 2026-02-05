import { useState, useRef } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useAuth } from '../../../context/AuthContext'
import { servicesApi, marketingApi, Service, CreateServiceData } from '../../../services/api'

const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000'

const categoryOptions = [
  { value: 'MYTHIC_PLUS', label: 'Mythic+' },
  { value: 'RAID', label: 'Raids' },
  { value: 'PVP', label: 'PvP' },
  { value: 'LEVELING', label: 'Leveling' },
  { value: 'ACHIEVEMENT', label: 'Achievements' },
]

export default function ServicesTab() {
  const { user, isAuthenticated } = useAuth()
  const queryClient = useQueryClient()
  const [editingService, setEditingService] = useState<Service | null>(null)
  const [isCreatingService, setIsCreatingService] = useState(false)
  const [showServiceImport, setShowServiceImport] = useState(false)
  const [serviceImportResult, setServiceImportResult] = useState<any>(null)
  const serviceImportRef = useRef<HTMLInputElement>(null)
  const [editingBundle, setEditingBundle] = useState<any>(null)
  const [isCreatingBundle, setIsCreatingBundle] = useState(false)

  const { data: servicesData, isLoading: servicesLoading, refetch: refetchServices } = useQuery({
    queryKey: ['admin-services'],
    queryFn: () => servicesApi.listAll(),
    enabled: isAuthenticated && user?.role === 'admin',
    staleTime: 0,
    gcTime: 0,
    refetchOnMount: 'always',
    refetchOnWindowFocus: true,
  })

  const { data: bundlesData, isLoading: bundlesLoading, refetch: refetchBundles } = useQuery({
    queryKey: ['admin-bundles'],
    queryFn: () => marketingApi.getAllBundles(),
    enabled: isAuthenticated && user?.role === 'admin',
    staleTime: 0,
    gcTime: 0,
    refetchOnMount: 'always',
    refetchOnWindowFocus: true,
  })

  const createServiceMutation = useMutation({
    mutationFn: (data: CreateServiceData) => servicesApi.create(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-services'] })
      queryClient.invalidateQueries({ queryKey: ['services'] })
      setIsCreatingService(false)
    },
    onError: (error: unknown) => {
      const axiosError = error as { response?: { data?: { detail?: string } } }
      const detail = axiosError.response?.data?.detail || 'Failed to create service'
      alert(detail)
    },
  })

  const updateServiceMutation = useMutation({
    mutationFn: ({ id, data }: { id: string; data: Partial<CreateServiceData> }) =>
      servicesApi.update(id, data),
    onError: (error: unknown) => {
      const axiosError = error as { response?: { data?: { detail?: string } } }
      const detail = axiosError.response?.data?.detail || 'Failed to update service'
      alert(detail)
    },
    onSuccess: async () => {
      setEditingService(null)
      await refetchServices()
      queryClient.invalidateQueries({ queryKey: ['services'] })
    },
  })

  const deleteServiceMutation = useMutation({
    mutationFn: (id: string) => servicesApi.delete(id),
    onError: (error: unknown) => {
      const axiosError = error as { response?: { data?: { detail?: string } } }
      const detail = axiosError.response?.data?.detail || 'Failed to delete service'
      alert(detail)
    },
    onSuccess: async () => {
      await refetchServices()
      queryClient.invalidateQueries({ queryKey: ['services'] })
    },
  })

  const uploadImageMutation = useMutation({
    mutationFn: ({ id, file }: { id: string; file: File }) =>
      servicesApi.uploadImage(id, file),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-services'] })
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
    },
    onError: (err: any) => {
      alert('Import failed: ' + (err.response?.data?.detail || err.message))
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
    onSuccess: async () => {
      await refetchBundles()
      queryClient.invalidateQueries({ queryKey: ['bundles'] })
      setIsCreatingBundle(false)
    },
  })

  const updateBundleMutation = useMutation({
    mutationFn: ({ id, data }: { id: string; data: Parameters<typeof marketingApi.updateBundle>[1] }) =>
      marketingApi.updateBundle(id, data),
    onSuccess: async () => {
      await refetchBundles()
      queryClient.invalidateQueries({ queryKey: ['bundles'] })
      setEditingBundle(null)
    },
  })

  const deleteBundleMutation = useMutation({
    mutationFn: (id: string) => marketingApi.deleteBundle(id),
    onSuccess: async () => {
      await refetchBundles()
      queryClient.invalidateQueries({ queryKey: ['bundles'] })
    },
    onError: (error: unknown) => {
      const axiosError = error as { response?: { data?: { detail?: string } } }
      const detail = axiosError.response?.data?.detail || 'Failed to delete bundle'
      alert(detail)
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
    } catch (err: any) {
      alert('Export failed: ' + (err.response?.data?.detail || err.message))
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

  const services: Service[] = servicesData?.data || []
  const bundles = bundlesData?.data?.bundles || []

  return (
    <>
      <div className="card p-4 sm:p-6">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
          <h2 className="text-lg sm:text-xl font-bold">Services</h2>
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
          <div className="text-center py-8 text-gray-400">Loading...</div>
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
                      />
                      <button
                        onClick={() => deleteImageMutation.mutate(service.id)}
                        className="absolute top-1 right-1 bg-red-600 hover:bg-red-700 text-white p-1 rounded text-xs"
                      >
                        X
                      </button>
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
                      {categoryOptions.find(c => c.value === service.category)?.label}
                    </p>
                    <p className="text-wow-gold text-sm mt-1">
                      EU: {service.price_eu.toLocaleString()}g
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
                    onClick={() => {
                      if (confirm('Delete this service?')) {
                        deleteServiceMutation.mutate(service.id)
                      }
                    }}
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
              onClick={() => setIsCreatingBundle(true)}
              className="btn-primary"
            >
              + Add Bundle
            </button>
          </div>

          {bundlesLoading ? (
            <div className="text-center py-8 text-gray-400">Loading...</div>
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
                        src={bundle.image_url}
                        alt={bundle.name}
                        className="w-full h-32 object-cover rounded"
                      />
                    </div>
                  )}
                  <div className="flex items-start justify-between">
                    <div className="flex-1">
                      <h3 className="font-bold">{bundle.name}</h3>
                      <p className="text-sm text-gray-400 line-clamp-2">{bundle.description}</p>
                      <p className="text-wow-gold text-sm mt-1">
                        EU: {bundle.price_eu?.toLocaleString()}g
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
                      onClick={() => setEditingBundle(bundle)}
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
                      onClick={() => {
                        if (confirm('Delete this bundle?')) {
                          deleteBundleMutation.mutate(bundle.id)
                        }
                      }}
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
      </div>

      {/* Service Import Modal */}
      {showServiceImport && (
        <div className="fixed inset-0 bg-black/90 flex items-center justify-center z-50 p-4">
          <div className="bg-[#12111f] border border-gray-600 rounded-lg p-6 max-w-2xl w-full max-h-[90vh] overflow-y-auto shadow-2xl">
            <div className="flex justify-between items-center mb-4">
              <h3 className="text-xl font-bold">Import Services</h3>
              <button
                onClick={() => {
                  setShowServiceImport(false)
                  setServiceImportResult(null)
                }}
                className="text-gray-400 hover:text-white text-2xl"
              >
                &times;
              </button>
            </div>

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
                  <div className="grid grid-cols-4 gap-3 text-sm mb-3">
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

            <div className="flex justify-end mt-4">
              <button
                onClick={() => {
                  setShowServiceImport(false)
                  setServiceImportResult(null)
                }}
                className="btn-secondary"
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Create Service Modal */}
      {isCreatingService && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
          <div className="bg-wow-card rounded-lg p-6 max-w-lg w-full max-h-[90vh] overflow-y-auto">
            <h2 className="text-xl font-bold mb-4">Create New Service</h2>
            <form
              onSubmit={(e) => {
                e.preventDefault()
                const form = e.target as HTMLFormElement
                const formData = new FormData(form)
                createServiceMutation.mutate({
                  name: formData.get('name') as string,
                  category: formData.get('category') as string,
                  description: formData.get('description') as string,
                  price_eu: parseInt(formData.get('price_eu') as string) || 0,
                  price_us: parseInt(formData.get('price_us') as string) || 0,
                  price_kr: parseInt(formData.get('price_kr') as string) || 0,
                  price_tw: parseInt(formData.get('price_tw') as string) || 0,
                  is_active: (formData.get('is_active') as string) === 'true',
                  sort_order: parseInt(formData.get('sort_order') as string) || 0,
                  default_boosters_required: parseInt(formData.get('default_boosters_required') as string) || 1,
                })
              }}
              className="space-y-4"
            >
              <div>
                <label className="block text-sm mb-1">Name</label>
                <input type="text" name="name" className="input" required />
              </div>
              <div>
                <label className="block text-sm mb-1">Category</label>
                <select name="category" className="select" required>
                  {categoryOptions.map(opt => (
                    <option key={opt.value} value={opt.value}>{opt.label}</option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-sm mb-1">Description</label>
                <textarea name="description" className="input" rows={3} required />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-sm mb-1">Price EU (gold)</label>
                  <input type="number" name="price_eu" className="input" defaultValue="0" />
                </div>
                <div>
                  <label className="block text-sm mb-1">Price US (gold)</label>
                  <input type="number" name="price_us" className="input" defaultValue="0" />
                </div>
                <div>
                  <label className="block text-sm mb-1">Price KR (gold)</label>
                  <input type="number" name="price_kr" className="input" defaultValue="0" />
                </div>
                <div>
                  <label className="block text-sm mb-1">Price TW (gold)</label>
                  <input type="number" name="price_tw" className="input" defaultValue="0" />
                </div>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-sm mb-1">Status</label>
                  <select name="is_active" className="select">
                    <option value="true">Active</option>
                    <option value="false">Inactive</option>
                  </select>
                </div>
                <div>
                  <label className="block text-sm mb-1">Sort Order</label>
                  <input type="number" name="sort_order" className="input" defaultValue="0" />
                </div>
              </div>
              <div>
                <label className="block text-sm mb-1">Required Boosters</label>
                <input type="number" name="default_boosters_required" className="input" defaultValue="1" min="1" max="40" />
                <p className="text-xs text-gray-500 mt-1">Number of boosters needed for this service (1 = solo, 5 = full party)</p>
              </div>
              <div className="flex space-x-3 pt-2">
                <button type="button" onClick={() => setIsCreatingService(false)} className="btn-secondary flex-1">
                  Cancel
                </button>
                <button type="submit" className="btn-primary flex-1">
                  Create
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Edit Service Modal */}
      {editingService && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
          <div className="bg-wow-card rounded-lg p-6 max-w-lg w-full max-h-[90vh] overflow-y-auto">
            <h2 className="text-xl font-bold mb-4">Edit Service</h2>
            <form
              onSubmit={(e) => {
                e.preventDefault()
                const form = e.target as HTMLFormElement
                const formData = new FormData(form)
                updateServiceMutation.mutate({
                  id: editingService.id,
                  data: {
                    name: formData.get('name') as string,
                    category: formData.get('category') as string,
                    description: formData.get('description') as string,
                    price_eu: parseInt(formData.get('price_eu') as string) || 0,
                    price_us: parseInt(formData.get('price_us') as string) || 0,
                    price_kr: parseInt(formData.get('price_kr') as string) || 0,
                    price_tw: parseInt(formData.get('price_tw') as string) || 0,
                    is_active: (formData.get('is_active') as string) === 'true',
                    sort_order: parseInt(formData.get('sort_order') as string) || 0,
                    default_boosters_required: parseInt(formData.get('default_boosters_required') as string) || 1,
                  }
                })
              }}
              className="space-y-4"
            >
              <div>
                <label className="block text-sm mb-1">Name</label>
                <input type="text" name="name" className="input" defaultValue={editingService.name} required />
              </div>
              <div>
                <label className="block text-sm mb-1">Category</label>
                <select name="category" className="select" defaultValue={editingService.category} required>
                  {categoryOptions.map(opt => (
                    <option key={opt.value} value={opt.value}>{opt.label}</option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-sm mb-1">Description</label>
                <textarea name="description" className="input" rows={3} defaultValue={editingService.description} required />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-sm mb-1">Price EU (gold)</label>
                  <input type="number" name="price_eu" className="input" defaultValue={editingService.price_eu} />
                </div>
                <div>
                  <label className="block text-sm mb-1">Price US (gold)</label>
                  <input type="number" name="price_us" className="input" defaultValue={editingService.price_us} />
                </div>
                <div>
                  <label className="block text-sm mb-1">Price KR (gold)</label>
                  <input type="number" name="price_kr" className="input" defaultValue={editingService.price_kr} />
                </div>
                <div>
                  <label className="block text-sm mb-1">Price TW (gold)</label>
                  <input type="number" name="price_tw" className="input" defaultValue={editingService.price_tw} />
                </div>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-sm mb-1">Status</label>
                  <select name="is_active" className="select" defaultValue={editingService.is_active ? 'true' : 'false'}>
                    <option value="true">Active</option>
                    <option value="false">Inactive</option>
                  </select>
                </div>
                <div>
                  <label className="block text-sm mb-1">Sort Order</label>
                  <input type="number" name="sort_order" className="input" defaultValue={editingService.sort_order} />
                </div>
              </div>
              <div>
                <label className="block text-sm mb-1">Required Boosters</label>
                <input type="number" name="default_boosters_required" className="input" defaultValue={editingService.default_boosters_required} min="1" max="40" />
                <p className="text-xs text-gray-500 mt-1">Number of boosters needed for this service (1 = solo, 5 = full party)</p>
              </div>
              <div className="flex space-x-3 pt-2">
                <button type="button" onClick={() => setEditingService(null)} className="btn-secondary flex-1">
                  Cancel
                </button>
                <button type="submit" className="btn-primary flex-1">
                  Save Changes
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Create Bundle Modal */}
      {isCreatingBundle && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
          <div className="bg-wow-card rounded-lg p-6 max-w-2xl w-full max-h-[90vh] overflow-y-auto">
            <h2 className="text-xl font-bold mb-4">Create New Bundle</h2>
            <form
              onSubmit={(e) => {
                e.preventDefault()
                const form = e.target as HTMLFormElement
                const formData = new FormData(form)
                const selectedServices = (formData.getAll('service_ids') as string[]).map(id => ({
                  service_id: id,
                  quantity: 1
                }))
                createBundleMutation.mutate({
                  name: formData.get('name') as string,
                  description: formData.get('description') as string,
                  discount_type: formData.get('discount_type') as string,
                  discount_value: parseInt(formData.get('discount_value') as string) || 0,
                  service_items: selectedServices,
                  price_eu: parseInt(formData.get('price_eu') as string) || 0,
                  price_us: parseInt(formData.get('price_us') as string) || 0,
                  price_kr: parseInt(formData.get('price_kr') as string) || 0,
                  price_tw: parseInt(formData.get('price_tw') as string) || 0,
                  image_url: formData.get('image_url') as string || undefined,
                  max_purchases: parseInt(formData.get('max_purchases') as string) || undefined,
                })
              }}
              className="space-y-4"
            >
              <div>
                <label className="block text-sm mb-1">Bundle Name</label>
                <input type="text" name="name" className="input" placeholder="e.g., Weekly M+ Pack" required />
              </div>
              <div>
                <label className="block text-sm mb-1">Description</label>
                <textarea name="description" className="input" rows={3} placeholder="Describe what's included in this bundle" required />
              </div>
              <div>
                <label className="block text-sm mb-1">Image URL (optional)</label>
                <input type="text" name="image_url" className="input" placeholder="https://example.com/image.jpg" />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-sm mb-1">Discount Type</label>
                  <select name="discount_type" className="select" required>
                    <option value="percentage">Percentage (%)</option>
                    <option value="flat">Flat (gold)</option>
                  </select>
                </div>
                <div>
                  <label className="block text-sm mb-1">Discount Value</label>
                  <input type="number" name="discount_value" className="input" placeholder="e.g., 10" required />
                </div>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-sm mb-1">Price EU (gold)</label>
                  <input type="number" name="price_eu" className="input" defaultValue="0" required />
                </div>
                <div>
                  <label className="block text-sm mb-1">Price US (gold)</label>
                  <input type="number" name="price_us" className="input" defaultValue="0" required />
                </div>
                <div>
                  <label className="block text-sm mb-1">Price KR (gold)</label>
                  <input type="number" name="price_kr" className="input" defaultValue="0" />
                </div>
                <div>
                  <label className="block text-sm mb-1">Price TW (gold)</label>
                  <input type="number" name="price_tw" className="input" defaultValue="0" />
                </div>
              </div>
              <div>
                <label className="block text-sm mb-1">Max Purchases (optional, leave 0 for unlimited)</label>
                <input type="number" name="max_purchases" className="input" defaultValue="0" />
              </div>
              <div>
                <label className="block text-sm mb-1">Included Services</label>
                <div className="bg-wow-accent rounded p-3 max-h-48 overflow-y-auto">
                  {services.length === 0 ? (
                    <p className="text-gray-400 text-sm">No services available</p>
                  ) : (
                    services.filter(s => s.is_active).map(service => (
                      <label key={service.id} className="flex items-center gap-2 py-1 cursor-pointer hover:bg-wow-card/50 px-2 rounded">
                        <input type="checkbox" name="service_ids" value={service.id} className="rounded" />
                        <span>{service.name}</span>
                        <span className="text-gray-400 text-sm">({service.price_eu.toLocaleString()}g)</span>
                      </label>
                    ))
                  )}
                </div>
              </div>
              <div className="flex space-x-3 pt-2">
                <button type="button" onClick={() => setIsCreatingBundle(false)} className="btn-secondary flex-1">
                  Cancel
                </button>
                <button type="submit" disabled={createBundleMutation.isPending} className="btn-primary flex-1">
                  {createBundleMutation.isPending ? 'Creating...' : 'Create Bundle'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Edit Bundle Modal */}
      {editingBundle && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
          <div className="bg-wow-card rounded-lg p-6 max-w-2xl w-full max-h-[90vh] overflow-y-auto">
            <h2 className="text-xl font-bold mb-4">Edit Bundle</h2>
            <form
              onSubmit={(e) => {
                e.preventDefault()
                const form = e.target as HTMLFormElement
                const formData = new FormData(form)
                const selectedServices = (formData.getAll('service_ids') as string[]).map(id => ({
                  service_id: id,
                  quantity: 1
                }))
                updateBundleMutation.mutate({
                  id: editingBundle.id,
                  data: {
                    name: formData.get('name') as string,
                    description: formData.get('description') as string,
                    discount_type: formData.get('discount_type') as string,
                    discount_value: parseInt(formData.get('discount_value') as string) || 0,
                    service_items: selectedServices,
                    price_eu: parseInt(formData.get('price_eu') as string) || 0,
                    price_us: parseInt(formData.get('price_us') as string) || 0,
                    price_kr: parseInt(formData.get('price_kr') as string) || 0,
                    price_tw: parseInt(formData.get('price_tw') as string) || 0,
                    image_url: formData.get('image_url') as string || undefined,
                    is_active: (formData.get('is_active') as string) === 'true',
                    max_purchases: parseInt(formData.get('max_purchases') as string) || undefined,
                  }
                })
              }}
              className="space-y-4"
            >
              <div>
                <label className="block text-sm mb-1">Bundle Name</label>
                <input type="text" name="name" className="input" defaultValue={editingBundle.name} required />
              </div>
              <div>
                <label className="block text-sm mb-1">Description</label>
                <textarea name="description" className="input" rows={3} defaultValue={editingBundle.description} required />
              </div>
              <div>
                <label className="block text-sm mb-1">Image URL (optional)</label>
                <input type="text" name="image_url" className="input" defaultValue={editingBundle.image_url || ''} />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-sm mb-1">Discount Type</label>
                  <select name="discount_type" className="select" defaultValue={editingBundle.discount_type} required>
                    <option value="percentage">Percentage (%)</option>
                    <option value="flat">Flat (gold)</option>
                  </select>
                </div>
                <div>
                  <label className="block text-sm mb-1">Discount Value</label>
                  <input type="number" name="discount_value" className="input" defaultValue={editingBundle.discount_value} required />
                </div>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-sm mb-1">Price EU (gold)</label>
                  <input type="number" name="price_eu" className="input" defaultValue={editingBundle.price_eu} required />
                </div>
                <div>
                  <label className="block text-sm mb-1">Price US (gold)</label>
                  <input type="number" name="price_us" className="input" defaultValue={editingBundle.price_us} required />
                </div>
                <div>
                  <label className="block text-sm mb-1">Price KR (gold)</label>
                  <input type="number" name="price_kr" className="input" defaultValue={editingBundle.price_kr} />
                </div>
                <div>
                  <label className="block text-sm mb-1">Price TW (gold)</label>
                  <input type="number" name="price_tw" className="input" defaultValue={editingBundle.price_tw} />
                </div>
              </div>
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
              <div>
                <label className="block text-sm mb-1">Included Services</label>
                <div className="bg-wow-accent rounded p-3 max-h-48 overflow-y-auto">
                  {services.length === 0 ? (
                    <p className="text-gray-400 text-sm">No services available</p>
                  ) : (
                    services.filter(s => s.is_active).map(service => (
                      <label key={service.id} className="flex items-center gap-2 py-1 cursor-pointer hover:bg-wow-card/50 px-2 rounded">
                        <input
                          type="checkbox"
                          name="service_ids"
                          value={service.id}
                          defaultChecked={editingBundle.items?.some((item: any) => item.service_id === service.id)}
                          className="rounded"
                        />
                        <span>{service.name}</span>
                        <span className="text-gray-400 text-sm">({service.price_eu.toLocaleString()}g)</span>
                      </label>
                    ))
                  )}
                </div>
              </div>
              <div className="flex space-x-3 pt-2">
                <button type="button" onClick={() => setEditingBundle(null)} className="btn-secondary flex-1">
                  Cancel
                </button>
                <button type="submit" disabled={updateBundleMutation.isPending} className="btn-primary flex-1">
                  {updateBundleMutation.isPending ? 'Saving...' : 'Save Changes'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </>
  )
}
