import type { AxiosResponse } from 'axios'
import type { UseQueryResult } from '@tanstack/react-query'
import { categoryName, type BoosterRecommendationsResponse, type Order } from '../../services/api'
import RecommendedBoosters from '../../components/admin/RecommendedBoosters'
import BlockTitle from '../../components/ui/BlockTitle'
import { FailedQuery } from '../../components/ui/QueryError'
import { counted } from '../../utils/format'
import { soldAs } from '../../utils/status'

interface AssignBoosterFormProps {
  order: Order
  recommendations: UseQueryResult<AxiosResponse<BoosterRecommendationsResponse>>
  assignBoosterMutation: {
    isPending: boolean
    variables?: { boosterId: string }
    mutate: (args: { orderId: string; boosterId: string; version?: number }) => void
  }
  onClose: () => void
}

export default function AssignBoosterForm({ order, recommendations, assignBoosterMutation, onClose }: AssignBoosterFormProps) {
  const found = recommendations.data?.data
  return (
    <div className="card p-4 sm:p-6">
      <BlockTitle>Assign Booster</BlockTitle>

      {found && (
        <p className="text-sm text-gray-400 mb-4">
          <span className="text-white">{soldAs(found)}</span>{found.service_category && ` · ${categoryName(found.service_category)}`} · {counted(found.total_available, 'booster')} available.
          {' '}Whoever said that it was paid, raised its price after that, or lowered how many boosters share it, is not in the list.
        </p>
      )}

      {recommendations.isLoading ? (
        <div className="space-y-2" aria-hidden="true">
          {Array.from({ length: 3 }).map((_, i) => (
            <div key={i} className="h-16 bg-wow-accent/50 animate-pulse rounded-lg" />
          ))}
        </div>
      ) : recommendations.isLoadingError ? (
        <FailedQuery query={recommendations} what="the recommended boosters" />
      ) : found && (
        <RecommendedBoosters
          boosters={found.recommendations}
          assign={{
            pending: assignBoosterMutation.isPending ? assignBoosterMutation.variables?.boosterId : undefined,
            to: (boosterId) => assignBoosterMutation.mutate({ orderId: order.id, boosterId, version: order.version }),
          }}
        />
      )}

      <button type="button" onClick={onClose} className="btn-secondary text-sm mt-4">Cancel</button>
    </div>
  )
}
