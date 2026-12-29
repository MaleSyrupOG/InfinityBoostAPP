import { dayOf, formatGold } from '../../../utils/format'
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useAuth } from '../../../context/AuthContext'
import { hasRole } from '../../../services/api/auth'
import { servicesApi, marketingApi, gamesApi, Service, Game, FlashSale, API_URL } from '../../../services/api'
import { ConfirmAction, useToast } from '../../../components/admin/shared'
import CountdownTimer from '../../../components/CountdownTimer'
import { useServicesTabMutations } from './useServicesTabMutations'
import ServiceImportPanel from './ServiceImportPanel'
import ServiceForm from './ServiceForm'
import BundleForm from './BundleForm'
import FlashSaleForm from './FlashSaleForm'
import { deadline } from '../../booster/shared/RollCountdown'
import { rolesText } from '../../../utils/team'
import { FailedQuery } from '../../../components/ui/QueryError'
import { apiReason } from '../../../utils/apiError'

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
  const { addToast } = useToast()
  const [editingService, setEditingService] = useState<Service | null>(null)
  const [isCreatingService, setIsCreatingService] = useState(false)
  const [showServiceImport, setShowServiceImport] = useState(false)
  const [serviceImportResult, setServiceImportResult] = useState<any>(null)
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
    enabled: isAuthenticated && hasRole(user, 'admin'),
    staleTime: 30_000,
  })

  const servicesQuery = useQuery({
    queryKey: ['admin-services'],
    queryFn: () => servicesApi.listAll(),
    enabled: isAuthenticated && hasRole(user, 'admin'),
    staleTime: 30_000,
  })

  const bundlesQuery = useQuery({
    queryKey: ['admin-bundles'],
    queryFn: () => marketingApi.getAllBundles(),
    enabled: isAuthenticated && hasRole(user, 'admin'),
    staleTime: 30_000,
  })

  const flashSalesQuery = useQuery({
    queryKey: ['admin-flash-sales'],
    queryFn: () => marketingApi.getAllFlashSales(),
    enabled: isAuthenticated && hasRole(user, 'admin'),
    staleTime: 30_000,
  })

  const { data: servicesData, isLoading: servicesLoading, refetch: refetchServices } = servicesQuery
  const { data: bundlesData, isLoading: bundlesLoading, refetch: refetchBundles } = bundlesQuery
  const { data: flashSalesData, isLoading: flashSalesLoading, refetch: refetchFlashSales } = flashSalesQuery

  const mutations = useServicesTabMutations({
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
  })

  // Asked each time: somebody can have bought it since. If it cannot be read, deleting it says why it is refused.
  const { data: deleteCheck, isFetching: checkingDelete } = useQuery({
    queryKey: ['service-delete-check', deleteServiceTarget],
    queryFn: () => servicesApi.checkDelete(deleteServiceTarget!),
    enabled: !!deleteServiceTarget,
    gcTime: 0,
  })
  const deleteRefusal = deleteCheck?.data.refusal

  const handleExportServices = async () => {
    try {
      const response = await servicesApi.exportJson()
      const data = response.data
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `services_export_${dayOf(new Date())}.json`
      a.click()
      URL.revokeObjectURL(url)
      addToast({ type: 'success', title: 'Services exported' })
    } catch (err: any) {
      addToast({ type: 'error', title: 'Export failed', message: apiReason(err, err.message) })
    }
  }

  const handleImageUpload = (serviceId: string, file: File) => {
    mutations.uploadImageMutation.mutate({ id: serviceId, file })
  }

  const allServices: Service[] = servicesData?.data || []
  const services = gameFilter === 'all'
    ? allServices
    : gameFilter === 'unassigned'
      ? allServices.filter(s => !s.game_id)
      : allServices.filter(s => s.game_id === gameFilter)
  const serviceToDelete = allServices.find(s => s.id === deleteServiceTarget)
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
        ) : servicesQuery.isLoadingError ? (
          <FailedQuery query={servicesQuery} what="the services" />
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
                          onClick={() => mutations.deleteImageMutation.mutate(service.id)}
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
                      {!!service.raid_max_players && 'From '}
                      {[
                        service.price_eu > 0 && `EU: ${formatGold(service.price_eu)}`,
                        service.price_us > 0 && `US: ${formatGold(service.price_us)}`,
                        service.price_kr > 0 && `KR: ${formatGold(service.price_kr)}`,
                        service.price_tw > 0 && `TW: ${formatGold(service.price_tw)}`,
                      ].filter(Boolean).join(' | ')}
                    </p>
                    {service.default_boosters_required > 1 && service.role_template && (
                      <p className="text-xs text-gray-400 mt-1">{rolesText(service.role_template)}</p>
                    )}
                  </div>
                  <div className="flex flex-col gap-1">
                    <span className={`text-xs px-2 py-1 rounded ${service.is_active ? 'bg-green-500/20 text-green-400' : 'bg-red-500/20 text-red-400'}`}>
                      {service.is_active ? 'Active' : 'Inactive'}
                    </span>
                    {!!service.raid_max_players && (
                      <span className="text-xs px-2 py-1 rounded bg-blue-500/20 text-blue-400">Raid of {service.raid_max_players}</span>
                    )}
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
                    onClick={() => mutations.updateServiceMutation.mutate({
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
          ) : bundlesQuery.isLoadingError ? (
            <FailedQuery query={bundlesQuery} what="the bundles" />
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
                          bundle.price_eu > 0 && `EU: ${formatGold(bundle.price_eu)}`,
                          bundle.price_us > 0 && `US: ${formatGold(bundle.price_us)}`,
                          bundle.price_kr > 0 && `KR: ${formatGold(bundle.price_kr)}`,
                          bundle.price_tw > 0 && `TW: ${formatGold(bundle.price_tw)}`,
                        ].filter(Boolean).join(' | ')}
                      </p>
                      <p className="text-xs text-gray-500 mt-1">
                        {bundle.discount_type === 'percentage' ? `${bundle.discount_value}% off` : `${bundle.discount_value}g off`}
                      </p>
                      <p className="text-xs text-gray-500">
                        {bundle.items?.length || 0} services included
                        {bundle.required_boosters > 1 && ` · Team of ${bundle.required_boosters}`}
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
                      onClick={() => mutations.updateBundleMutation.mutate({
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
          ) : flashSalesQuery.isLoadingError ? (
            <FailedQuery query={flashSalesQuery} what="the flash sales" />
          ) : flashSales.length === 0 ? (
            <div className="text-center py-8 text-gray-400">No flash sales created yet</div>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
              {flashSales.map((sale) => {
                const now = new Date()
                const startsAt = deadline(sale.starts_at)
                const endsAt = deadline(sale.ends_at)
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
                          {sale.discount_type === 'percentage' ? `${sale.discount_value}% off` : `${formatGold(sale.discount_value)} off`}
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
                        onClick={() => mutations.updateFlashSaleMutation.mutate({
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

      <ServiceImportPanel
        isOpen={showServiceImport}
        onClose={() => { setShowServiceImport(false); setServiceImportResult(null) }}
        serviceImportResult={serviceImportResult}
        importServicesMutation={mutations.importServicesMutation}
      />

      <ServiceForm
        isOpen={isServiceFormOpen}
        editingService={editingService}
        games={availableGames}
        onClose={() => { setIsCreatingService(false); setEditingService(null) }}
        onImageUpload={handleImageUpload}
        onImageDelete={(id) => mutations.deleteImageMutation.mutate(id)}
        createServiceMutation={mutations.createServiceMutation}
        updateServiceMutation={mutations.updateServiceMutation}
        addToast={addToast}
      />

      <BundleForm
        isOpen={isBundleFormOpen}
        editingBundle={editingBundle}
        games={availableGames}
        allServices={allServices}
        bundleFormGameId={bundleFormGameId}
        setBundleFormGameId={setBundleFormGameId}
        onClose={() => { setIsCreatingBundle(false); setEditingBundle(null) }}
        createBundleMutation={mutations.createBundleMutation}
        updateBundleMutation={mutations.updateBundleMutation}
        uploadBundleImageMutation={mutations.uploadBundleImageMutation}
        deleteBundleImageMutation={mutations.deleteBundleImageMutation}
        setEditingBundle={setEditingBundle}
      />

      {/* Delete Service Confirmation: a service that was sold is only disabled */}
      {deleteRefusal ? (
        <ConfirmAction
          isOpen={!!deleteServiceTarget}
          onCancel={() => setDeleteServiceTarget(null)}
          onConfirm={() => {
            mutations.updateServiceMutation.mutate({ id: deleteServiceTarget!, data: { is_active: false } })
            setDeleteServiceTarget(null)
          }}
          title="This Service Cannot Be Deleted"
          message={serviceToDelete?.is_active ? deleteRefusal : `${deleteRefusal}. It is disabled already.`}
          confirmLabel={serviceToDelete?.is_active ? 'Disable' : undefined}
          cancelLabel={serviceToDelete?.is_active ? 'Cancel' : 'Close'}
          isNotice={!serviceToDelete?.is_active}
          variant="warning"
        />
      ) : (
        <ConfirmAction
          isOpen={!!deleteServiceTarget}
          onCancel={() => setDeleteServiceTarget(null)}
          onConfirm={() => {
            if (deleteServiceTarget) mutations.deleteServiceMutation.mutate(deleteServiceTarget)
          }}
          title="Delete Service"
          message={checkingDelete
            ? 'Checking whether anybody bought it...'
            : 'Are you sure you want to delete this service? This action cannot be undone.'}
          confirmLabel="Delete"
          variant="danger"
          requireConfirmText="DELETE"
          isPending={checkingDelete || mutations.deleteServiceMutation.isPending}
        />
      )}

      {/* Delete Bundle Confirmation */}
      <ConfirmAction
        isOpen={!!deleteBundleTarget}
        onCancel={() => setDeleteBundleTarget(null)}
        onConfirm={() => {
          if (deleteBundleTarget) mutations.deleteBundleMutation.mutate(deleteBundleTarget)
        }}
        title="Delete Bundle"
        message="Are you sure you want to delete this bundle? This action cannot be undone."
        confirmLabel="Delete"
        variant="danger"
        requireConfirmText="DELETE"
        isPending={mutations.deleteBundleMutation.isPending}
      />

      <FlashSaleForm
        isOpen={isFlashSaleFormOpen}
        editingFlashSale={editingFlashSale}
        allServices={allServices}
        onClose={() => { setIsCreatingFlashSale(false); setEditingFlashSale(null) }}
        createFlashSaleMutation={mutations.createFlashSaleMutation}
        updateFlashSaleMutation={mutations.updateFlashSaleMutation}
      />

      {/* Delete Flash Sale Confirmation */}
      <ConfirmAction
        isOpen={!!deleteFlashSaleTarget}
        onCancel={() => setDeleteFlashSaleTarget(null)}
        onConfirm={() => {
          if (deleteFlashSaleTarget) mutations.deleteFlashSaleMutation.mutate(deleteFlashSaleTarget)
        }}
        title="Delete Flash Sale"
        message="Are you sure you want to delete this flash sale? This action cannot be undone."
        confirmLabel="Delete"
        variant="danger"
        requireConfirmText="DELETE"
        isPending={mutations.deleteFlashSaleMutation.isPending}
      />
    </>
  )
}
