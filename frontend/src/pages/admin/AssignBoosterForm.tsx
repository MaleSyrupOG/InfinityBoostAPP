import { Order } from '../../services/api'

interface AssignBoosterFormProps {
  order: Order
  recommendationsData: any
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
            Service: <span className="text-white">{recommendationsData.data.service_name || 'Unknown'}</span>
            {recommendationsData.data.service_category && (
              <span className="ml-2 text-xs px-2 py-0.5 bg-gray-700 rounded">{recommendationsData.data.service_category}</span>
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
      ) : recommendationsData?.data?.recommendations.length === 0 ? (
        <div className="text-center py-6 text-gray-400 text-sm">No boosters available</div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          {recommendationsData?.data?.recommendations.map((rec: any, index: number) => (
            <div
              key={rec.booster_id}
              className={`flex items-center justify-between p-3 rounded-lg transition-colors ${
                rec.flags.top_choice
                  ? 'bg-green-500/10 border border-green-500/30'
                  : rec.is_eligible
                    ? 'bg-wow-accent hover:bg-wow-accent/80'
                    : 'bg-gray-800/50 opacity-60'
              }`}
            >
              <div className="flex items-center space-x-3 min-w-0">
                <div className="text-sm font-bold text-gray-500 w-5 shrink-0">#{index + 1}</div>
                {rec.booster_avatar ? (
                  <img src={rec.booster_avatar} alt="" className="w-8 h-8 rounded-full shrink-0" />
                ) : (
                  <div className="w-8 h-8 rounded-full bg-gray-700 flex items-center justify-center shrink-0">
                    <span className="text-gray-400 text-sm">{rec.booster_name?.[0]?.toUpperCase()}</span>
                  </div>
                )}
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5 flex-wrap">
                    <span className="font-semibold text-sm truncate">{rec.booster_name}</span>
                    {rec.flags.top_choice && (
                      <span className="text-xs px-1.5 py-0.5 bg-green-500/20 text-green-400 rounded">Top</span>
                    )}
                    {rec.has_specialty && (
                      <span className="text-xs px-1.5 py-0.5 bg-purple-500/20 text-purple-400 rounded">Spec</span>
                    )}
                  </div>
                  <div className="flex items-center gap-2 text-xs text-gray-400 mt-0.5">
                    <span>Score: {rec.score}</span>
                    <span>Rating: {rec.rating ? rec.rating.toFixed(1) : 'N/A'}</span>
                    <span className={rec.flags.capacity_warning ? 'text-orange-400' : ''}>{rec.current_orders}/{rec.max_concurrent}</span>
                  </div>
                  {!rec.is_eligible && (
                    <div className="text-xs text-red-400 mt-0.5">
                      {rec.at_capacity && 'At capacity'}
                      {rec.below_min_rating && 'Below min rating'}
                    </div>
                  )}
                </div>
              </div>
              <button
                onClick={() => assignBoosterMutation.mutate({ orderId: order.id, boosterId: rec.booster_id, version: order.version })}
                disabled={!rec.is_eligible || assignBoosterMutation.isPending}
                className={`px-3 py-1.5 rounded text-xs font-semibold shrink-0 transition-colors ${
                  rec.is_eligible
                    ? 'bg-blue-600 hover:bg-blue-700 text-white'
                    : 'bg-gray-700 text-gray-500 cursor-not-allowed'
                }`}
              >
                {assignBoosterMutation.isPending ? '...' : 'Assign'}
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
