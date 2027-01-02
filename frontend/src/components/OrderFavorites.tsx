import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router'
import { toast } from 'sonner'
import { customerExperienceApi, OrderFavorite } from '../services/api'
import { apiReason } from '../utils/apiError'
import { characterIn, counted, formatDate } from '../utils/format'
import { ConfirmAction } from './admin/shared/ConfirmAction'
import TeamNotice from './TeamNotice'
import { FailedQuery } from './ui/QueryError'

const howOften = ({ times_used, last_used_at }: OrderFavorite) =>
  times_used ? `Used ${counted(times_used, 'time')}${last_used_at ? `, last on ${formatDate(last_used_at)}` : ''}` : 'Never used'

export default function OrderFavorites() {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const [asked, setAsked] = useState<OrderFavorite | null>(null)

  const query = useQuery({
    queryKey: ['favorites'],
    queryFn: () => customerExperienceApi.getFavorites(),
  })

  const deleteMutation = useMutation({
    mutationFn: (id: string) => customerExperienceApi.deleteFavorite(id),
    onSuccess: () => {
      toast.success('Favorite deleted')
      queryClient.invalidateQueries({ queryKey: ['favorites'] })
    },
    onError: (error) => toast.error(apiReason(error, 'Failed to delete the favorite')),
    onSettled: () => setAsked(null),
  })

  const favorites: OrderFavorite[] = query.data?.data || []

  if (favorites.length === 0 && !query.isLoadingError) return null

  return (
    <section aria-labelledby="favorites-title" className="card p-4 sm:p-6">
      <h2 id="favorites-title" className="text-lg sm:text-xl font-bold mb-4">Favorites</h2>

      {query.isLoadingError ? <FailedQuery query={query} what="your favorites" /> : <ul className="space-y-3">
        {favorites.map((favorite) => (
          <li key={favorite.id} className="bg-midnight-void/50 rounded-lg p-4 flex items-start justify-between gap-4">
            <div className="flex-1 min-w-0 break-words">
              <div className="font-medium">{favorite.name}</div>
              <div className="text-sm text-gray-400">{favorite.service_name}</div>
              <TeamNotice boosters={favorite.required_boosters} className="text-xs mt-1" />
              <div className="text-xs text-gray-400 mt-1">
                {characterIn({ name: favorite.character_name, realm: favorite.character_realm, region: favorite.region, faction: favorite.faction })}
              </div>
              <div className="text-xs text-gray-400 mt-1">{howOften(favorite)}</div>
            </div>

            <div className="flex flex-col gap-1 shrink-0">
              {/* As the one of My Orders: it opens the window of the order, filled in and with its price */}
              <button type="button" onClick={() => navigate(`/service/${favorite.service_id}?favorite=${favorite.id}`)} className="btn-primary text-sm">
                Reorder
              </button>
              <button type="button" onClick={() => setAsked(favorite)} aria-label={`Delete ${favorite.name}`} className="min-h-[44px] text-sm text-red-400 hover:text-red-300 hover:underline">
                Delete
              </button>
            </div>
          </li>
        ))}
      </ul>}

      <ConfirmAction
        isOpen={!!asked}
        title="Delete Favorite?"
        message={asked ? `“${asked.name}” will not be in your favorites any more. Your orders stay as they are.` : ''}
        confirmLabel="Delete"
        isPending={deleteMutation.isPending}
        onConfirm={() => asked && deleteMutation.mutate(asked.id)}
        onCancel={() => setAsked(null)}
      />
    </section>
  )
}
