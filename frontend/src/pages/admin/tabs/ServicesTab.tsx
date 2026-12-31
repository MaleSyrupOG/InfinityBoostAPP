import { dayOf } from '../../../utils/format'
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Navigate, useLocation } from 'react-router'
import { useAuth } from '../../../context/AuthContext'
import { hasRole } from '../../../services/api/auth'
import { categoryName, Game, gamesApi, Service, servicesApi } from '../../../services/api'
import { ConfirmAction, useToast } from '../../../components/admin/shared'
import EmptyState from '../../../components/EmptyState'
import PageHead, { CreateButton } from '../../../components/admin/PageHead'
import RemoveImageDialog, { type ImageToRemove } from '../../../components/admin/RemoveImageDialog'
import StatusBadge from '../../../components/ui/StatusBadge'
import { ROUTES } from '../../../constants/routes'
import { useServicesTabMutations } from './useServicesTabMutations'
import CardGridSkeleton, { CARD_GRID } from './CardGridSkeleton'
import CatalogButtons from './CatalogButtons'
import CatalogImage from './CatalogImage'
import RegionPrices from './RegionPrices'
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
  const [serviceToDelete, setDeleteServiceTarget] = useState<Service | null>(null)
  const [image, setImage] = useState<ImageToRemove | null>(null)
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
    queryKey: ['service-delete-check', serviceToDelete?.id],
    queryFn: () => servicesApi.checkDelete(serviceToDelete!.id),
    enabled: !!serviceToDelete,
    gcTime: 0,
  })
  const deleteRefusal = deleteCheck?.data.refusal && `${serviceToDelete?.name}: ${deleteCheck.data.refusal}`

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
      addToast({ type: 'error', title: 'Failed to export the services', message: apiReason(err, err.message) })
    }
  }

  const allServices: Service[] = servicesData?.data || []
  const services = gameFilter === 'all'
    ? allServices
    : gameFilter === 'unassigned'
      ? allServices.filter(s => !s.game_id)
      : allServices.filter(s => s.game_id === gameFilter)
  const availableGames: Game[] = gamesData?.data || []
  const isServiceFormOpen = isCreatingService || !!editingService

  /** The image as it is now, which is not saved with the form. */
  const imageOf = (service: Service, isInForm = false) => (
    <CatalogImage
      name={service.name} url={(allServices.find(({ id }) => id === service.id) ?? service).image_url} isInForm={isInForm}
      isUploading={mutations.uploadImageMutation.isPending && mutations.uploadImageMutation.variables.id === service.id}
      onUpload={(file) => mutations.uploadImageMutation.mutate({ id: service.id, file })}
      onRemove={() => setImage({ of: service.name, onRemove: () => mutations.deleteImageMutation.mutate(service.id) })}
    />
  )

  // The bundles and the sales were in this page: an address of before with one of them opens theirs
  if (/[?#&](bundle|sale|flash-sale)s?\b/i.test(search + hash)) return <Navigate to={ROUTES.adminCatalogBundles} replace />

  return (
    <div className="space-y-4 sm:space-y-6">
      <PageHead main={<CreateButton onClick={() => setIsCreatingService(true)}>Create Service</CreateButton>}>
        <select value={gameFilter} onChange={(e) => setGameFilter(e.target.value)} className="select text-sm w-full sm:w-40" aria-label="Game">
          <option value="all">All Games</option>
          <option value="unassigned">Unassigned</option>
          {availableGames.map(g => (
            <option key={g.id} value={g.id}>
              {g.name}{g.subtitle ? ` - ${g.subtitle}` : ''}
            </option>
          ))}
        </select>
        <div className="flex gap-2">
          <button type="button" onClick={() => setShowServiceImport(true)} className="btn-secondary text-sm flex-1 whitespace-nowrap">Import JSON</button>
          <button type="button" onClick={handleExportServices} className="btn-secondary text-sm flex-1 whitespace-nowrap">Export JSON</button>
        </div>
      </PageHead>

      <div className="card p-4 sm:p-6">
        {servicesLoading ? (
          <CardGridSkeleton count={3} />
        ) : servicesQuery.isLoadingError ? (
          <FailedQuery query={servicesQuery} what="the services" />
        ) : services.length === 0 ? (
          allServices.length > 0 ? (
            <EmptyState variant="generic" title="No Services Match Your Filters" action={{ label: 'Clear Filters', onClick: () => setGameFilter('all') }} />
          ) : <EmptyState variant="generic" title="No Services Yet" />
        ) : (
          <div className={CARD_GRID}>
            {services.map((service) => (
              <article key={service.id} aria-label={service.name} className="bg-wow-accent rounded-lg p-4 flex flex-col min-w-0">
                {imageOf(service)}

                <div className="flex items-start justify-between gap-3 mt-3">
                  <div className="flex-1 min-w-0 break-words">
                    <h3 className="font-bold">{service.name}</h3>
                    <p className="text-sm text-gray-400">
                      {categoryName(service.category)}
                    </p>
                    {service.game && (
                      <p className="text-xs text-purple-400 mt-0.5">
                        {service.game.name}{service.game.subtitle ? ` - ${service.game.subtitle}` : ''}
                      </p>
                    )}
                    <p className="text-wow-gold text-sm mt-1"><RegionPrices of={service} isFrom={!!service.raid_max_players} /></p>
                    {service.default_boosters_required > 1 && service.role_template && (
                      <p className="text-xs text-gray-400 mt-1">{rolesText(service.role_template)}</p>
                    )}
                  </div>
                  <div className="flex flex-col items-end gap-1">
                    <StatusBadge kind="on_off" status={service.is_active ? 'on' : 'off'} />
                    {!!service.raid_max_players && (
                      <span className="text-xs font-medium px-2 py-0.5 rounded bg-blue-500/20 text-blue-400 whitespace-nowrap">Raid of {service.raid_max_players}</span>
                    )}
                    {service.default_boosters_required > 1 && (
                      <span className="text-xs font-medium px-2 py-0.5 rounded bg-purple-500/20 text-purple-400 whitespace-nowrap">
                        {service.default_boosters_required} boosters
                      </span>
                    )}
                  </div>
                </div>

                <CatalogButtons
                  isOn={service.is_active} onEdit={() => setEditingService(service)} onDelete={() => setDeleteServiceTarget(service)}
                  onTurn={(is_active) => mutations.updateServiceMutation.mutate({ id: service.id, data: { is_active } })}
                />
              </article>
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
        image={editingService && imageOf(editingService, true)}
        createServiceMutation={mutations.createServiceMutation}
        updateServiceMutation={mutations.updateServiceMutation}
        addToast={addToast}
      />

      {/* Delete Service Confirmation: a service that was sold is only turned off */}
      {deleteRefusal ? (
        <ConfirmAction
          isOpen={!!serviceToDelete}
          onCancel={() => setDeleteServiceTarget(null)}
          onConfirm={() => {
            mutations.updateServiceMutation.mutate({ id: serviceToDelete!.id, data: { is_active: false } })
            setDeleteServiceTarget(null)
          }}
          title="This Service Cannot Be Deleted"
          message={serviceToDelete?.is_active ? deleteRefusal : `${deleteRefusal}. It is off already.`}
          confirmLabel={serviceToDelete?.is_active ? 'Turn Off' : undefined}
          cancelLabel={serviceToDelete?.is_active ? 'Cancel' : 'Close'}
          isNotice={!serviceToDelete?.is_active}
          variant="warning"
        />
      ) : (
        <ConfirmAction
          isOpen={!!serviceToDelete}
          onCancel={() => setDeleteServiceTarget(null)}
          onConfirm={() => {
            if (serviceToDelete) mutations.deleteServiceMutation.mutate(serviceToDelete.id)
          }}
          title="Delete Service"
          message={checkingDelete
            ? 'Checking whether anybody bought it...'
            : `This deletes ${serviceToDelete?.name} for good.`}
          confirmLabel="Delete"
          variant="danger"
          requireConfirmText="DELETE"
          isPending={checkingDelete || mutations.deleteServiceMutation.isPending}
        />
      )}

      <RemoveImageDialog image={image} onClose={() => setImage(null)} />
    </div>
  )
}
