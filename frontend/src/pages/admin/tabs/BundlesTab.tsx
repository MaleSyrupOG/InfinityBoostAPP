import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import CountdownTimer from '../../../components/CountdownTimer'
import PageHead, { CreateButton } from '../../../components/admin/PageHead'
import RemoveImageDialog, { type ImageToRemove } from '../../../components/admin/RemoveImageDialog'
import { ConfirmAction, useToast } from '../../../components/admin/shared'
import BlockTitle from '../../../components/ui/BlockTitle'
import { FailedQuery } from '../../../components/ui/QueryError'
import StatusBadge from '../../../components/ui/StatusBadge'
import { useAuth } from '../../../context/AuthContext'
import { Bundle, categoryName, FlashSale, Game, gamesApi, marketingApi, Service, servicesApi } from '../../../services/api'
import { hasRole } from '../../../services/api/auth'
import { counted, formatDateTime, formatGold, formatPercent } from '../../../utils/format'
import { deadline } from '../../booster/shared/RollCountdown'
import BundleForm from './BundleForm'
import CardGridSkeleton, { CARD_GRID } from './CardGridSkeleton'
import CatalogButtons from './CatalogButtons'
import CatalogImage from './CatalogImage'
import FlashSaleForm from './FlashSaleForm'
import RegionPrices from './RegionPrices'
import { useBundlesTabMutations } from './useBundlesTabMutations'

/** How much something is off: "15% off" or "5,000g off". */
const howMuchOff = ({ discount_type, discount_value }: { discount_type: string; discount_value: number }) => (
  `${discount_type === 'percentage' ? formatPercent(discount_value) : formatGold(discount_value)} off`
)

/** Bundles & Sales: what is sold together, and what costs less for some days. */
export default function BundlesTab() {
  const { user, isAuthenticated } = useAuth()
  const { addToast } = useToast()
  const [editingBundle, setEditingBundle] = useState<any>(null)
  const [isCreatingBundle, setIsCreatingBundle] = useState(false)
  const [deleteBundleTarget, setDeleteBundleTarget] = useState<Bundle | null>(null)
  const [image, setImage] = useState<ImageToRemove | null>(null)
  const [gameFilter, setGameFilter] = useState<string>('all')
  const [bundleFormGameId, setBundleFormGameId] = useState<string>('')
  const [editingFlashSale, setEditingFlashSale] = useState<FlashSale | null>(null)
  const [isCreatingFlashSale, setIsCreatingFlashSale] = useState(false)
  const [deleteFlashSaleTarget, setDeleteFlashSaleTarget] = useState<FlashSale | null>(null)
  const enabled = isAuthenticated && hasRole(user, 'admin')

  // For the forms: what a bundle has, and what a sale is of
  const { data: gamesData } = useQuery({ queryKey: ['admin-games-list'], queryFn: () => gamesApi.listAll(), enabled, staleTime: 30_000 })
  const { data: servicesData } = useQuery({ queryKey: ['admin-services'], queryFn: () => servicesApi.listAll(), enabled, staleTime: 30_000 })

  const bundlesQuery = useQuery({ queryKey: ['admin-bundles'], queryFn: () => marketingApi.getAllBundles(), enabled, staleTime: 30_000 })
  const flashSalesQuery = useQuery({ queryKey: ['admin-flash-sales'], queryFn: () => marketingApi.getAllFlashSales(), enabled, staleTime: 30_000 })
  const { data: bundlesData, isLoading: bundlesLoading, refetch: refetchBundles } = bundlesQuery
  const { data: flashSalesData, isLoading: flashSalesLoading, refetch: refetchFlashSales } = flashSalesQuery

  const mutations = useBundlesTabMutations({
    addToast,
    setIsCreatingBundle,
    setEditingBundle,
    setDeleteBundleTarget,
    setIsCreatingFlashSale,
    setEditingFlashSale,
    setDeleteFlashSaleTarget,
    refetchBundles,
    refetchFlashSales,
  })

  const games: Game[] = gamesData?.data || []
  const allServices: Service[] = servicesData?.data || []
  const flashSales: FlashSale[] = flashSalesData?.data?.flash_sales || []
  const allBundles = bundlesData?.data?.bundles || []
  const bundles = gameFilter === 'all'
    ? allBundles
    : gameFilter === 'unassigned'
      ? allBundles.filter((b: any) => !b.game_id)
      : allBundles.filter((b: any) => b.game_id === gameFilter)

  /** The image as it is now, which is not saved with the form. */
  const imageOf = (bundle: any, isInForm = false) => (
    <CatalogImage
      name={bundle.name} url={(allBundles.find((one: any) => one.id === bundle.id) ?? bundle).image_url} isInForm={isInForm}
      isUploading={mutations.uploadBundleImageMutation.isPending && mutations.uploadBundleImageMutation.variables.id === bundle.id}
      onUpload={(file) => mutations.uploadBundleImageMutation.mutate({ id: bundle.id, file })}
      onRemove={() => setImage({ of: bundle.name, onRemove: () => mutations.deleteBundleImageMutation.mutate(bundle.id) })}
    />
  )

  return (
    <>
      <div className="space-y-4 sm:space-y-6">
        <PageHead />

        <div className="card p-4 sm:p-6">
          <div className="flex flex-col sm:flex-row sm:flex-wrap sm:items-center justify-between gap-x-3 max-sm:mb-4">
            <BlockTitle>Bundles</BlockTitle>
            <div className="flex flex-col sm:flex-row gap-2 sm:mb-4 sm:ml-auto">
              <select value={gameFilter} onChange={(e) => setGameFilter(e.target.value)} className="select text-sm w-full sm:w-40 max-sm:order-last" aria-label="Game">
                <option value="all">All Games</option>
                <option value="unassigned">Unassigned</option>
                {games.map((game) => (
                  <option key={game.id} value={game.id}>{game.name}{game.subtitle ? ` - ${game.subtitle}` : ''}</option>
                ))}
              </select>
              <CreateButton onClick={() => { setBundleFormGameId(''); setIsCreatingBundle(true) }}>Create Bundle</CreateButton>
            </div>
          </div>

          {bundlesLoading ? (
            <CardGridSkeleton count={2} />
          ) : bundlesQuery.isLoadingError ? (
            <FailedQuery query={bundlesQuery} what="the bundles" />
          ) : bundles.length === 0 ? (
            <div className="text-sm text-gray-400 text-center py-4">
              {allBundles.length ? 'No bundles match your filters' : 'No bundles yet'}
              {allBundles.length > 0 && (
                <button type="button" onClick={() => setGameFilter('all')} className="btn-secondary text-sm block mx-auto mt-3">Clear Filters</button>
              )}
            </div>
          ) : (
            <div className={CARD_GRID}>
              {bundles.map((bundle: any) => {
                const game = games.find(({ id }) => id === bundle.game_id)
                return (
                  <article key={bundle.id} aria-label={bundle.name} className="bg-wow-accent rounded-lg p-4 flex flex-col min-w-0">
                    {imageOf(bundle)}
                    <div className="flex items-start justify-between gap-3 mt-3">
                      <div className="flex-1 min-w-0 break-words">
                        <h3 className="font-bold">{bundle.name}</h3>
                        <p className="text-sm text-gray-400 line-clamp-2">{bundle.description}</p>
                        {game && <p className="text-xs text-purple-400 mt-0.5">{game.name}{game.subtitle ? ` - ${game.subtitle}` : ''}</p>}
                        <p className="text-wow-gold text-sm mt-1"><RegionPrices of={bundle} /></p>
                        <p className="text-xs text-gray-400 mt-1">{howMuchOff(bundle)}</p>
                        <p className="text-xs text-gray-400">
                          {counted(bundle.items?.length || 0, 'service')} included
                          {bundle.required_boosters > 1 && ` · Team of ${bundle.required_boosters}`}
                        </p>
                      </div>
                      <div className="flex flex-col items-end gap-1">
                        <StatusBadge kind="on_off" status={bundle.is_active ? 'on' : 'off'} />
                        {bundle.times_purchased > 0 && <span className="text-xs text-gray-400 whitespace-nowrap">{bundle.times_purchased} sold</span>}
                      </div>
                    </div>
                    <CatalogButtons
                      isOn={bundle.is_active} onDelete={() => setDeleteBundleTarget(bundle)}
                      onEdit={() => { setBundleFormGameId(bundle.game_id || ''); setEditingBundle(bundle) }}
                      onTurn={(is_active) => mutations.updateBundleMutation.mutate({ id: bundle.id, data: { is_active } })}
                    />
                  </article>
                )
              })}
            </div>
          )}
        </div>

        <div className="card p-4 sm:p-6">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-x-3">
            <BlockTitle>Flash Sales</BlockTitle>
            <div className="flex flex-col mb-4"><CreateButton onClick={() => setIsCreatingFlashSale(true)}>Create Flash Sale</CreateButton></div>
          </div>

          {flashSalesLoading ? (
            <CardGridSkeleton count={2} />
          ) : flashSalesQuery.isLoadingError ? (
            <FailedQuery query={flashSalesQuery} what="the flash sales" />
          ) : flashSales.length === 0 ? (
            <p className="text-sm text-gray-400 text-center py-4">No flash sales yet</p>
          ) : (
            <div className={CARD_GRID}>
              {flashSales.map((sale) => {
                const now = new Date()
                const isOver = deadline(sale.ends_at) <= now, isUpcoming = deadline(sale.starts_at) > now
                const state = isOver ? 'over' : !sale.is_active ? 'off' : isUpcoming ? 'upcoming' : 'on'

                return (
                  <article key={sale.id} aria-label={sale.name} className="bg-wow-accent rounded-lg p-4 flex flex-col min-w-0">
                    <div className="flex items-start justify-between gap-3">
                      <div className="flex-1 min-w-0 break-words">
                        <h3 className="font-bold">{sale.name}</h3>
                        {sale.description && <p className="text-sm text-gray-400 line-clamp-2">{sale.description}</p>}
                        <p className="text-wow-gold text-sm mt-1">{howMuchOff(sale)}</p>
                        <p className="text-xs text-gray-400 mt-0.5">
                          Applies to: {sale.applies_to === 'all' ? 'All services' : sale.applies_to === 'category' ? categoryName(sale.category ?? '') : counted(sale.service_ids?.length || 0, 'service')}
                        </p>
                        {sale.times_used > 0 && <p className="text-xs text-gray-400">{counted(sale.times_used, 'use')}</p>}
                      </div>
                      <StatusBadge kind="on_off" status={state} />
                    </div>

                    {state === 'on' && (
                      <div className="mt-2">
                        <span className="text-xs text-gray-400">Ends in: </span>
                        <CountdownTimer endTime={sale.ends_at} className="text-xs" />
                      </div>
                    )}
                    {state === 'upcoming' && <p className="text-xs text-gray-400 mt-2">Starts {formatDateTime(sale.starts_at)}</p>}

                    <CatalogButtons
                      isOn={sale.is_active} onEdit={() => setEditingFlashSale(sale)} onDelete={() => setDeleteFlashSaleTarget(sale)}
                      onTurn={(is_active) => mutations.updateFlashSaleMutation.mutate({ id: sale.id, data: { is_active } })}
                    />
                  </article>
                )
              })}
            </div>
          )}
        </div>
      </div>

      <BundleForm
        isOpen={isCreatingBundle || !!editingBundle}
        editingBundle={editingBundle}
        games={games}
        allServices={allServices}
        bundleFormGameId={bundleFormGameId}
        setBundleFormGameId={setBundleFormGameId}
        onClose={() => { setIsCreatingBundle(false); setEditingBundle(null) }}
        createBundleMutation={mutations.createBundleMutation}
        updateBundleMutation={mutations.updateBundleMutation}
        image={editingBundle && imageOf(editingBundle, true)}
      />

      <RemoveImageDialog image={image} onClose={() => setImage(null)} />

      {/* Delete Bundle Confirmation */}
      <ConfirmAction
        isOpen={!!deleteBundleTarget}
        onCancel={() => setDeleteBundleTarget(null)}
        onConfirm={() => {
          if (deleteBundleTarget) mutations.deleteBundleMutation.mutate(deleteBundleTarget.id)
        }}
        title="Delete Bundle"
        message={`This deletes ${deleteBundleTarget?.name} for good.`}
        confirmLabel="Delete"
        variant="danger"
        requireConfirmText="DELETE"
        isPending={mutations.deleteBundleMutation.isPending}
      />

      <FlashSaleForm
        isOpen={isCreatingFlashSale || !!editingFlashSale}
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
          if (deleteFlashSaleTarget) mutations.deleteFlashSaleMutation.mutate(deleteFlashSaleTarget.id)
        }}
        title="Delete Flash Sale"
        message={`This deletes ${deleteFlashSaleTarget?.name} for good.`}
        confirmLabel="Delete"
        variant="danger"
        requireConfirmText="DELETE"
        isPending={mutations.deleteFlashSaleMutation.isPending}
      />
    </>
  )
}
