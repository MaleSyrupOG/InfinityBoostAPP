import { utcDate } from '../utils/format'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { useGoToOrder } from '../hooks/useGoToOrder'
import { useOrderId } from '../hooks/useOrderId'
import { customerExperienceApi, OrderFavorite } from '../services/api'
import { apiReason } from '../utils/apiError'
import TeamNotice from './TeamNotice'

/** Each favourite has its own button, and its own name for the order it asks for. It cannot be edited: it always asks for the
 *  same. */
function ReorderButton({ favorite }: { favorite: OrderFavorite }) {
  const queryClient = useQueryClient()
  const askFor = useOrderId(`favorite/${favorite.id}`)
  const goToOrder = useGoToOrder()
  const reorder = useMutation({
    mutationFn: () => askFor({}, (orderId) => customerExperienceApi.reorderFromFavorite(favorite.id, orderId)),
    onSuccess: (response) => {
      queryClient.invalidateQueries({ queryKey: ['favorites'] })
      goToOrder(response.data.order_number)
    },
    onError: (error) => toast.error(apiReason(error, 'Failed to create the order. Please try again.')),
  })

  // Also until the page of the order is there: they do not order twice
  const isOrdering = reorder.isPending || reorder.isSuccess

  return (
    <button onClick={() => reorder.mutate()} disabled={isOrdering} className="btn-primary text-sm px-4 py-1.5">
      {isOrdering ? '...' : 'Reorder'}
    </button>
  )
}

export default function OrderFavorites() {
  const queryClient = useQueryClient()

  const { data, isLoading } = useQuery({
    queryKey: ['favorites'],
    queryFn: () => customerExperienceApi.getFavorites(),
  })

  const deleteMutation = useMutation({
    mutationFn: (id: string) => customerExperienceApi.deleteFavorite(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['favorites'] })
    },
  })

  const favorites: OrderFavorite[] = data?.data || []

  if (isLoading) {
    return (
      <div className="card p-6 animate-pulse">
        <div className="h-6 bg-gray-700 rounded w-1/3 mb-4"></div>
        <div className="space-y-3">
          <div className="h-16 bg-gray-700 rounded"></div>
          <div className="h-16 bg-gray-700 rounded"></div>
        </div>
      </div>
    )
  }

  if (favorites.length === 0) {
    return (
      <div className="card p-6 text-center">
        <div className="text-4xl mb-4">⭐</div>
        <h3 className="text-lg font-bold mb-2">No Favorites Yet</h3>
        <p className="text-gray-400 text-sm">
          Save your order configurations for quick reordering
        </p>
      </div>
    )
  }

  const formatDate = (dateString: string | null) => {
    if (!dateString) return 'Never used'
    return utcDate(dateString).toLocaleDateString('en-US', {
      month: 'short',
      day: 'numeric',
    })
  }

  return (
    <div className="card p-6">
      <h3 className="text-lg font-bold mb-4 flex items-center gap-2">
        <span className="text-xl">⭐</span>
        Quick Reorder ({favorites.length})
      </h3>

      <div className="space-y-3">
        {favorites.map((favorite) => (
          <div
            key={favorite.id}
            className="bg-midnight-void/50 rounded-lg p-4 hover:bg-midnight-void/70 transition-colors"
          >
            <div className="flex items-start justify-between gap-4">
              <div className="flex-1 min-w-0">
                <div className="font-medium text-wow-gold truncate">{favorite.name}</div>
                <div className="text-sm text-gray-400">{favorite.service_name}</div>
                <TeamNotice boosters={favorite.required_boosters} className="text-xs mt-1" />
                <div className="text-xs text-gray-500 mt-1">
                  {favorite.character_name} @ {favorite.character_realm} ({favorite.region.toUpperCase()})
                </div>
                <div className="flex items-center gap-3 mt-2 text-xs text-gray-500">
                  <span>Used {favorite.times_used}x</span>
                  <span>Last: {formatDate(favorite.last_used_at)}</span>
                </div>
              </div>

              <div className="flex flex-col gap-2">
                <ReorderButton favorite={favorite} />
                <button
                  onClick={() => deleteMutation.mutate(favorite.id)}
                  disabled={deleteMutation.isPending}
                  className="text-xs text-gray-500 hover:text-red-400 transition-colors"
                >
                  Remove
                </button>
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}
