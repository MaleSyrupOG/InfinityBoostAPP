import Avatar from './Avatar'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'
import { customerApi, categoryName, BoosterProfile } from '../services/api'
import { StarRatingNumeric as StarRating } from './StarRating'
import StatusBadge from './ui/StatusBadge'
import BoosterBadge from './BoosterBadge'
import EmptyState from './EmptyState'
import { Loading } from './InfinityLoader'
import { FailedQuery } from './ui/QueryError'
import { availability } from '../utils/status'
import { counted } from '../utils/format'

const HOMEPAGE_DISPLAY_LIMIT = 6

/** `card`: the look of each one, which is the one of the other cards of the page. */
function BoosterProfiles({ card }: { card: string }) {
  const query = useQuery({
    queryKey: ['boosters'],
    queryFn: async () => {
      const res = await customerApi.getBoosters()
      return res.data as BoosterProfile[]
    },
    staleTime: 30_000,
    refetchInterval: 30_000,
  })

  const { data: boosters } = query

  if (query.isLoading) {
    return <Loading>Loading the boosters...</Loading>
  }

  if (query.isLoadingError) return <FailedQuery query={query} what="the boosters" />

  if (!boosters?.length) {
    return <EmptyState variant="generic" title="No Boosters Yet" />
  }

  const displayed = boosters.slice(0, HOMEPAGE_DISPLAY_LIMIT)

  return (
    <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
      {displayed.map((booster) => (
        <Link key={booster.id} to={`/boosters/${booster.id}`} className={card}>
          <div className="flex items-start space-x-4">
            <Avatar src={booster.discord_avatar} name={booster.discord_username} className="w-16 h-16 text-2xl" />
            <div className="flex-1 min-w-0">
              <h3 className="font-bold text-lg min-w-0 break-words">{booster.discord_username}</h3>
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
                {categoryName(specialty)}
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
              {counted(booster.total_completed, 'order')} completed
            </span>
            <StatusBadge kind="booster" status={availability(booster.is_available)} />
          </div>
        </Link>
      ))}
    </div>
  )
}

export default BoosterProfiles
