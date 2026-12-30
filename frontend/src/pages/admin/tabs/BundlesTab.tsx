import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import PageTitle from '../../../components/PageTitle'
import CountdownTimer from '../../../components/CountdownTimer'
import DeletePictureDialog, { type PictureToDelete } from '../../../components/admin/DeletePictureDialog'
import { ConfirmAction, useToast } from '../../../components/admin/shared'
import { FailedQuery } from '../../../components/ui/QueryError'
import { useAuth } from '../../../context/AuthContext'
import { API_URL, categoryName, FlashSale, Game, gamesApi, marketingApi, Service, servicesApi } from '../../../services/api'
import { hasRole } from '../../../services/api/auth'
import { counted, formatGold, formatPercent } from '../../../utils/format'
import { deadline } from '../../booster/shared/RollCountdown'
import BundleForm from './BundleForm'
import CardGridSkeleton from './CardGridSkeleton'
import FlashSaleForm from './FlashSaleForm'
import { useBundlesTabMutations } from './useBundlesTabMutations'

/** Bundles & Sales: what is sold together, and what costs less for some days. */
export default function BundlesTab() {
  const { user, isAuthenticated } = useAuth()
  const { addToast } = useToast()
  const [editingBundle, setEditingBundle] = useState<any>(null)
  const [isCreatingBundle, setIsCreatingBundle] = useState(false)
  const [deleteBundleTarget, setDeleteBundleTarget] = useState<string | null>(null)
  const [picture, setPicture] = useState<PictureToDelete | null>(null)
  const [gameFilter, setGameFilter] = useState<string>('all')
  const [bundleFormGameId, setBundleFormGameId] = useState<string>('')
  const [editingFlashSale, setEditingFlashSale] = useState<FlashSale | null>(null)
  const [isCreatingFlashSale, setIsCreatingFlashSale] = useState(false)
  const [deleteFlashSaleTarget, setDeleteFlashSaleTarget] = useState<string | null>(null)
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

  return (
    <>
      <div className="space-y-4 sm:space-y-6">
        <PageTitle />

        <div className="card p-4 sm:p-6">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
            <div className="flex items-center gap-3">
              <h2 className="text-lg sm:text-xl font-bold">Bundles</h2>
              <select value={gameFilter} onChange={(e) => setGameFilter(e.target.value)} className="select text-sm py-1" aria-label="Game">
                <option value="all">All Games</option>
                <option value="unassigned">Unassigned</option>
                {games.map((game) => (
                  <option key={game.id} value={game.id}>{game.name}{game.subtitle ? ` - ${game.subtitle}` : ''}</option>
                ))}
              </select>
            </div>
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
            <div className="text-center py-8 text-gray-400">{allBundles.length ? 'No bundles match this filter' : 'No bundles created yet'}</div>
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
                        const game = games.find(g => g.id === bundle.game_id)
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
                        {bundle.discount_type === 'percentage' ? `${formatPercent(bundle.discount_value)} off` : `${formatGold(bundle.discount_value)} off`}
                      </p>
                      <p className="text-xs text-gray-500">
                        {counted(bundle.items?.length || 0, 'service')} included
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

        <div className="card p-4 sm:p-6">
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
                          {sale.discount_type === 'percentage' ? `${formatPercent(sale.discount_value)} off` : `${formatGold(sale.discount_value)} off`}
                        </p>
                        <p className="text-xs text-gray-500 mt-0.5">
                          Applies to: {sale.applies_to === 'all' ? 'All services' : sale.applies_to === 'category' ? categoryName(sale.category ?? '') : counted(sale.service_ids?.length || 0, 'service')}
                        </p>
                        {sale.times_used > 0 && (
                          <p className="text-xs text-gray-500">{counted(sale.times_used, 'use')}</p>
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
        uploadBundleImageMutation={mutations.uploadBundleImageMutation}
        deleteBundleImageMutation={mutations.deleteBundleImageMutation}
        onDeletePicture={setPicture}
        setEditingBundle={setEditingBundle}
      />

      <DeletePictureDialog picture={picture} onClose={() => setPicture(null)} />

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
