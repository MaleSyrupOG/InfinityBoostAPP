import { formatGold } from '../utils/format'
import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { customerExperienceApi, OrderFavorite } from '../services/api'
import TeamNotice from './TeamNotice'

export default function OrderFavorites() {
  const queryClient = useQueryClient()
  const [reorderingId, setReorderingId] = useState<string | null>(null)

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

  const reorderMutation = useMutation({
    mutationFn: (favoriteId: string) => customerExperienceApi.reorderFromFavorite(favoriteId),
    onSuccess: (response) => {
      setReorderingId(null)
      queryClient.invalidateQueries({ queryKey: ['favorites'] })
      // Show success message or redirect
      toast.success(`Order ${response.data.order_number} created! Total: ${formatGold(response.data.total_gold)}`)
    },
    onError: (error: { response?: { data?: { detail?: unknown } } }) => {
      setReorderingId(null)
      const detail = error.response?.data?.detail
      toast.error(typeof detail === 'string' ? detail : 'Failed to create the order. Please try again.')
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
    return new Date(dateString).toLocaleDateString('en-US', {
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
                <button
                  onClick={() => {
                    setReorderingId(favorite.id)
                    reorderMutation.mutate(favorite.id)
                  }}
                  disabled={reorderingId === favorite.id}
                  className="btn-primary text-sm px-4 py-1.5"
                >
                  {reorderingId === favorite.id ? '...' : 'Reorder'}
                </button>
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
