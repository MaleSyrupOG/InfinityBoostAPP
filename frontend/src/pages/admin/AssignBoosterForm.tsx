import type { BoosterRecommendationsResponse, Order } from '../../services/api'
import RecommendedBoosters from '../../components/admin/RecommendedBoosters'
import { categoryName } from '../../services/api'
import { soldAs } from '../../utils/status'

interface AssignBoosterFormProps {
  order: Order
  recommendationsData: { data: BoosterRecommendationsResponse } | undefined
  recommendationsLoading: boolean
  assignBoosterMutation: {
    isPending: boolean
    mutate: (args: { orderId: string; boosterId: string; version?: number }) => void
  }
  onClose: () => void
}

export default function AssignBoosterForm({
  order,
  recommendationsData,
  recommendationsLoading,
  assignBoosterMutation,
  onClose,
}: AssignBoosterFormProps) {
  return (
    <div className="card p-5">
      <div className="flex items-center justify-between mb-4">
        <h2 className="text-sm font-semibold text-gray-400 uppercase tracking-wider">Assign Booster</h2>
        <button
          onClick={onClose}
          className="text-xs text-gray-400 hover:text-white transition-colors"
        >
          Cancel
        </button>
      </div>

      {recommendationsData?.data && (
        <div className="bg-midnight-deep rounded-lg p-3 mb-4 text-sm">
          <p className="text-gray-400">
            Service: <span className="text-white">{soldAs(recommendationsData.data)}</span>
            {recommendationsData.data.service_category && (
              <span className="ml-2 text-xs px-2 py-0.5 bg-gray-700 rounded">{categoryName(recommendationsData.data.service_category)}</span>
            )}
          </p>
          <p className="text-gray-400">
            Available: <span className="text-green-400">{recommendationsData.data.total_available}</span>
          </p>
        </div>
      )}

      {recommendationsLoading ? (
        <div className="space-y-2">
          {Array.from({ length: 3 }).map((_, i) => (
            <div key={i} className="h-16 bg-wow-accent/50 animate-pulse rounded-lg" />
          ))}
        </div>
      ) : recommendationsData && (
        <RecommendedBoosters
          boosters={recommendationsData.data.recommendations}
          assign={{
            isPending: assignBoosterMutation.isPending,
            can: (booster) => booster.is_eligible,
            to: (boosterId) => assignBoosterMutation.mutate({ orderId: order.id, boosterId, version: order.version }),
          }}
        />
      )}
    </div>
  )
}
