import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'
import { customerApi, BoosterProfile } from '../services/api'
import { StarRatingNumeric as StarRating } from './StarRating'
import BoosterBadge from './BoosterBadge'
import { useGame } from '../context/GameContext'

const HOMEPAGE_DISPLAY_LIMIT = 6

function BoosterProfiles() {
  const { selectedGameId } = useGame()
  const { data: boosters, isLoading } = useQuery({
    queryKey: ['boosters', selectedGameId],
    queryFn: async () => {
      const res = await customerApi.getBoosters(undefined, selectedGameId || undefined)
      return res.data as BoosterProfile[]
    },
  })

  if (isLoading) {
    return (
      <div className="text-center py-8 text-gray-400">Loading boosters...</div>
    )
  }

  if (!boosters?.length) {
    return (
      <div className="text-center py-8 text-gray-400">
        No boosters available at the moment.
      </div>
    )
  }

  const displayed = boosters.slice(0, HOMEPAGE_DISPLAY_LIMIT)
  const hasMore = boosters.length > HOMEPAGE_DISPLAY_LIMIT

  return (
    <>
      <div className="grid md:grid-cols-2 lg:grid-cols-3 gap-6">
        {displayed.map((booster) => (
          <Link key={booster.id} to={`/boosters/${booster.id}`} className="card hover:border-wow-gold/50 transition-colors block">
            <div className="flex items-start space-x-4">
              {booster.discord_avatar ? (
                <img
                  src={booster.discord_avatar}
                  alt=""
                  className="w-16 h-16 rounded-full"
                />
              ) : (
                <div className="w-16 h-16 rounded-full bg-gray-700 flex items-center justify-center text-2xl">
                  🎮
                </div>
              )}
              <div className="flex-1">
                <div className="flex items-center justify-between">
                  <h3 className="font-bold text-lg">{booster.discord_username}</h3>
                  <span
                    className={`w-3 h-3 rounded-full ${
                      booster.is_available ? 'bg-green-500' : 'bg-gray-500'
                    }`}
                    title={booster.is_available ? 'Available' : 'Busy'}
                  />
                </div>
                <StarRating rating={booster.average_rating} />
              </div>
            </div>

            {booster.booster_bio && (
              <p className="mt-4 text-gray-300 text-sm">{booster.booster_bio}</p>
            )}

            <div className="mt-4 flex flex-wrap gap-2">
              {booster.booster_specialties.map((specialty, index) => (
                <span
                  key={index}
                  className="px-2 py-1 bg-wow-accent/30 text-wow-gold text-xs rounded"
                >
                  {specialty}
                </span>
              ))}
            </div>

            {booster.badges?.length > 0 && (
              <div className="mt-3 flex flex-wrap gap-1.5">
                {booster.badges.slice(0, 2).map((badge) => (
                  <BoosterBadge key={badge.key} badge={badge} size="sm" />
                ))}
              </div>
            )}

            <div className="mt-4 pt-4 border-t border-gray-700 flex items-center justify-between text-sm">
              <span className="text-gray-400">
                {booster.total_completed} orders completed
              </span>
              <span
                className={`px-2 py-1 rounded text-xs ${
                  booster.is_available
                    ? 'bg-green-500/20 text-green-400'
                    : 'bg-gray-500/20 text-gray-400'
                }`}
              >
                {booster.is_available ? 'Available Now' : 'Currently Busy'}
              </span>
            </div>
          </Link>
        ))}
      </div>

      {hasMore && (
        <div className="text-center mt-8">
          <Link
            to="/join-team"
            className="inline-flex items-center gap-2 text-wow-gold hover:text-yellow-300 transition-colors font-semibold"
          >
            View All {boosters.length} Boosters
            <span aria-hidden="true">&rarr;</span>
          </Link>
        </div>
      )}
    </>
  )
}

export default BoosterProfiles
