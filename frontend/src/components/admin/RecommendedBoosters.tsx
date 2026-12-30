import type { BoosterRecommendation } from '../../services/api'
import { counted } from '../../utils/format'

interface RecommendedBoostersProps {
  boosters: BoosterRecommendation[]
  /** Without it the list is only to read. `can` says who has a button that works. */
  assign?: { isPending: boolean; can: (booster: BoosterRecommendation) => boolean; to: (boosterId: string) => void }
  className?: string
}

/** The boosters as the API ranks them for an order, with how many points each one got from each thing. */
export default function RecommendedBoosters({ boosters, assign, className = 'grid grid-cols-1 lg:grid-cols-2 gap-3' }: RecommendedBoostersProps) {
  if (boosters.length === 0) return <div className="text-center py-6 text-gray-400 text-sm">No boosters available</div>
  return (
    <ol aria-label="Recommended boosters" className={className}>
      {boosters.map((rec, index) => (
        <li
          key={rec.booster_id}
          className={`flex items-center justify-between gap-3 p-3 rounded-lg transition-colors ${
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
                <span className="font-semibold text-sm truncate" title={rec.booster_name}>{rec.booster_name}</span>
                {rec.flags.top_choice && (
                  <span className="text-xs px-1.5 py-0.5 bg-green-500/20 text-green-400 rounded">Top</span>
                )}
                {rec.has_specialty && (
                  <span className="text-xs px-1.5 py-0.5 bg-purple-500/20 text-purple-400 rounded">Spec</span>
                )}
              </div>
              <div className="flex flex-wrap items-center gap-x-2 text-xs text-gray-400 mt-0.5">
                <span className="text-white">{counted(rec.score, 'point')}</span>
                <span>Rating: {rec.rating ? rec.rating.toFixed(1) : 'N/A'}</span>
                <span className={rec.flags.capacity_warning ? 'text-orange-400' : ''}>{rec.current_orders}/{rec.max_concurrent}</span>
              </div>
              <div className="flex flex-wrap gap-x-2 text-xs text-gray-400 mt-0.5">
                {Object.entries(rec.points).map(([key, points]) => (
                  <span key={key} className="whitespace-nowrap">{key[0].toUpperCase()}{key.slice(1)} {points}</span>
                ))}
              </div>
              {rec.unknown.length > 0 && (
                <div className="text-xs text-gray-500 mt-0.5">Not known yet: {rec.unknown.join(', ')}</div>
              )}
              {!rec.is_eligible && (
                <div className="text-xs text-red-400 mt-0.5">
                  {[rec.at_capacity && 'At capacity', rec.below_min_rating && 'Below min rating'].filter(Boolean).join(' · ')}
                </div>
              )}
            </div>
          </div>
          {assign && (
            <button
              onClick={() => assign.to(rec.booster_id)}
              disabled={!assign.can(rec) || assign.isPending}
              className={`px-3 py-1.5 rounded text-xs font-semibold shrink-0 transition-colors ${
                !assign.can(rec)
                  ? 'bg-gray-700 text-gray-500 cursor-not-allowed'
                  : rec.at_capacity
                    ? 'bg-orange-600 hover:bg-orange-700 text-white'
                    : 'bg-blue-600 hover:bg-blue-700 text-white'
              }`}
            >
              {assign.isPending ? '...' : 'Assign'}
            </button>
          )}
        </li>
      ))}
    </ol>
  )
}
