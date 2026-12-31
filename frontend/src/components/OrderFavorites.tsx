import { formatDate } from '../utils/format'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router'
import { customerExperienceApi, OrderFavorite } from '../services/api'
import TeamNotice from './TeamNotice'

export default function OrderFavorites() {
  const queryClient = useQueryClient()
  const navigate = useNavigate()

  const { data } = useQuery({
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

  if (favorites.length === 0) return null

  return (
    <div className="card p-4 sm:p-6">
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
                  <span>Last: {favorite.last_used_at ? formatDate(favorite.last_used_at) : 'Never used'}</span>
                </div>
              </div>

              <div className="flex flex-col gap-2">
                {/* As the one of My Orders: it opens the window of the order, filled in and with its price */}
                <button onClick={() => navigate(`/service/${favorite.service_id}?favorite=${favorite.id}`)} className="btn-primary text-sm px-4 py-1.5">
                  Reorder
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
