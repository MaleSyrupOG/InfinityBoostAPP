import { useQuery } from '@tanstack/react-query'
import { customerApi, BoosterProfile } from '../services/api'

function StarRating({ rating }: { rating: number | null }) {
  if (rating === null) return <span className="text-gray-500 text-sm">No ratings yet</span>

  return (
    <div className="flex items-center space-x-1">
      <span className="text-wow-gold text-lg">★</span>
      <span className="font-bold">{rating.toFixed(1)}</span>
    </div>
  )
}

function BoosterProfiles() {
  const { data: boosters, isLoading } = useQuery({
    queryKey: ['boosters'],
    queryFn: async () => {
      const res = await customerApi.getBoosters()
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

  return (
    <div className="grid md:grid-cols-2 lg:grid-cols-3 gap-6">
      {boosters.map((booster) => (
        <div key={booster.id} className="card hover:border-wow-gold/50 transition-colors">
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
        </div>
      ))}
    </div>
  )
}

export default BoosterProfiles
