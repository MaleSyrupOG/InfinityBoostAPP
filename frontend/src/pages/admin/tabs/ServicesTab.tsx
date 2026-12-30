import PageTitle from '../../../components/PageTitle'
import { dayOf, formatGold } from '../../../utils/format'
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Navigate, useLocation } from 'react-router'
import { useAuth } from '../../../context/AuthContext'
import { hasRole } from '../../../services/api/auth'
import { API_URL, categoryName, Game, gamesApi, Service, servicesApi } from '../../../services/api'
import { ConfirmAction, useToast } from '../../../components/admin/shared'
import DeletePictureDialog, { type PictureToDelete } from '../../../components/admin/DeletePictureDialog'
import { ROUTES } from '../../../constants/routes'
import { useServicesTabMutations } from './useServicesTabMutations'
import CardGridSkeleton from './CardGridSkeleton'
import ServiceImportPanel from './ServiceImportPanel'
import ServiceForm from './ServiceForm'
import { rolesText } from '../../../utils/team'
import { FailedQuery } from '../../../components/ui/QueryError'
import { apiReason } from '../../../utils/apiError'

export default function ServicesTab() {
  const { user, isAuthenticated } = useAuth()
  const { addToast } = useToast()
  const { search, hash } = useLocation()
  const [editingService, setEditingService] = useState<Service | null>(null)
  const [isCreatingService, setIsCreatingService] = useState(false)
  const [showServiceImport, setShowServiceImport] = useState(false)
  const [serviceImportResult, setServiceImportResult] = useState<any>(null)
  const [deleteServiceTarget, setDeleteServiceTarget] = useState<string | null>(null)
  const [picture, setPicture] = useState<PictureToDelete | null>(null)
  const [gameFilter, setGameFilter] = useState<string>('all')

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

  const { data: servicesData, isLoading: servicesLoading, refetch: refetchServices } = servicesQuery

  const mutations = useServicesTabMutations({
    addToast,
    setIsCreatingService,
    setEditingService,
    setDeleteServiceTarget,
    setServiceImportResult,
    refetchServices,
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
  const isServiceFormOpen = isCreatingService || !!editingService

  // The bundles and the sales were in this page: an address of before with one of them opens theirs
  if (/[?#&](bundle|sale|flash-sale)s?\b/i.test(search + hash)) return <Navigate to={ROUTES.adminCatalogBundles} replace />

  return (
    <>
      <div className="card p-4 sm:p-6">
        <div className="flex flex-col xl:flex-row xl:items-center justify-between gap-3 mb-4">
          <div className="flex items-center gap-3">
            <PageTitle />
            <select
              value={gameFilter}
              onChange={(e) => setGameFilter(e.target.value)}
              className="select text-sm py-1"
              aria-label="Game"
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
                          onClick={() => setPicture({ of: service.name, onDelete: () => mutations.deleteImageMutation.mutate(service.id) })}
                          aria-label={`Delete the picture of ${service.name}`}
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
                      {categoryName(service.category)}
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
        onImageDelete={({ id, name }) => setPicture({ of: name, onDelete: () => mutations.deleteImageMutation.mutate(id) })}
        createServiceMutation={mutations.createServiceMutation}
        updateServiceMutation={mutations.updateServiceMutation}
        addToast={addToast}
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

      <DeletePictureDialog picture={picture} onClose={() => setPicture(null)} />
    </>
  )
}
