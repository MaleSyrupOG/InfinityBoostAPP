import Avatar from '../components/Avatar'
import { CircleCheck, ThumbsUp } from 'lucide-react'
import { useParams, useSearchParams } from 'react-router'
import { useQuery } from '@tanstack/react-query'
import { customerApi, categoryName, BoosterProfile as BoosterProfileType, BoosterReviewsResponse, Review } from '../services/api'
import InfinityLoader from '../components/InfinityLoader'
import { SEO } from '../components/SEO'
import StarRating from '../components/StarRating'
import StatCard, { StatCards } from '../components/ui/StatCard'
import StatusBadge from '../components/ui/StatusBadge'
import BoosterBadge from '../components/BoosterBadge'
import TrustScoreBreakdown from '../components/TrustScoreBreakdown'
import { formatCount, formatDate } from '../utils/format'
import { isNotThere } from '../utils/apiError'
import { availability } from '../utils/status'
import BackLink from '../components/ui/BackLink'
import PreviousNext from '../components/ui/PreviousNext'
import { FailedQuery } from '../components/ui/QueryError'
import { ROUTES } from '../constants/routes'
import NotFound from './NotFound'

interface ReviewCardProps {
  review: Review
}

function ReviewCard({ review }: ReviewCardProps) {
  const date = formatDate(review.created_at)

  return (
    <div className="card p-5">
      <div className="flex items-start justify-between gap-3 mb-3">
        <div className="min-w-0 break-words">
          <div className="font-medium">{review.customer_name}</div>
          <div className="text-sm text-gray-400">
            {review.service_name}{review.team_size > 1 && ` · For a team of ${review.team_size}`}
          </div>
        </div>
        <div className="shrink-0"><StarRating rating={review.rating} /></div>
      </div>

      {review.is_verified && (
        <span className="text-xs text-green-400 flex items-center gap-1 mb-2">
          <CircleCheck size={14} aria-hidden="true" /> Verified Purchase
        </span>
      )}

      {review.comment && (
        <p className="text-gray-300 mb-3">{review.comment}</p>
      )}

      {/* Detailed ratings */}
      {(review.communication_rating !== null || review.speed_rating !== null || review.skill_rating !== null) && (
        <div className="flex flex-wrap gap-3 mb-3 text-sm">
          {review.communication_rating !== null && (
            <span className="text-gray-400">
              Communication: <span className="text-wow-gold">{review.communication_rating}/5</span>
            </span>
          )}
          {review.speed_rating !== null && (
            <span className="text-gray-400">
              Speed: <span className="text-wow-gold">{review.speed_rating}/5</span>
            </span>
          )}
          {review.skill_rating !== null && (
            <span className="text-gray-400">
              Skill: <span className="text-wow-gold">{review.skill_rating}/5</span>
            </span>
          )}
        </div>
      )}

      <div className="flex items-center justify-between text-sm text-gray-400">
        <span>{date}</span>
        {review.would_recommend && (
          <span className="inline-flex items-center gap-1 text-green-400"><ThumbsUp size={14} aria-hidden="true" /> Would recommend</span>
        )}
      </div>
    </div>
  )
}

function BoosterProfile() {
  const { id } = useParams<{ id: string }>()
  const [searchParams, setSearchParams] = useSearchParams()

  const rawPage = Number(searchParams.get('page') || '1')
  const page = Number.isFinite(rawPage) && rawPage >= 1 ? Math.floor(rawPage) : 1

  const profile = useQuery({
    queryKey: ['booster', id],
    queryFn: () => customerApi.getBooster(id!),
    enabled: !!id,
  })

  const reviewsQuery = useQuery({
    queryKey: ['booster-reviews', id, page],
    queryFn: () => customerApi.getBoosterReviews(id!, page),
    enabled: !!id,
  })

  const booster: BoosterProfileType | undefined = profile.data?.data
  const reviewsResponse: BoosterReviewsResponse | undefined = reviewsQuery.data?.data

  const handlePageChange = (newPage: number) => {
    const params = new URLSearchParams(searchParams)
    if (newPage === 1) {
      params.delete('page')
    } else {
      params.set('page', String(newPage))
    }
    setSearchParams(params, { replace: true })
  }

  if (profile.isLoading) {
    return (
      <div className="py-12">
        <div className="container mx-auto px-4">
          <div className="text-center flex flex-col items-center gap-4">
            <InfinityLoader size="lg" color="gold" />
            <p className="text-gray-400">Loading booster profile...</p>
          </div>
        </div>
      </div>
    )
  }

  if (!booster) {
    if (!isNotThere(profile.error)) return <div className="container mx-auto max-w-xl px-4 py-12"><FailedQuery query={profile} what="this booster" /></div>
    return <NotFound what="Booster">They may not be in the team any more.</NotFound>
  }

  const isNewBooster = booster.total_completed === 0

  const boosterJsonLd: Record<string, unknown> = {
    "@context": "https://schema.org",
    "@type": "Person",
    "name": booster.discord_username,
    ...(booster.booster_specialties.length > 0 ? { "knowsAbout": booster.booster_specialties.map(categoryName) } : {}),
    ...(booster.average_rating !== null && reviewsResponse && reviewsResponse.total > 0
      ? {
          "aggregateRating": {
            "@type": "AggregateRating",
            "ratingValue": String(booster.average_rating.toFixed(1)),
            "reviewCount": String(reviewsResponse.total),
            "bestRating": "5",
            "worstRating": "1",
          },
        }
      : {}),
  }

  return (
    <main className="py-8 sm:py-12">
      <SEO
        title={`${booster.discord_username} — Booster Profile | Infinity Boost`}
        description={
          booster.booster_bio
            ? booster.booster_bio.slice(0, 160)
            : `View ${booster.discord_username}'s booster profile, ratings, and reviews on Infinity Boost.`
        }
        keywords={`WoW boost, ${booster.discord_username}, booster profile, reviews`}
        canonical={`https://infinityboost.me/boosters/${booster.id}`}
        jsonLd={boosterJsonLd}
      />
      <div className="container mx-auto px-4">
        {/* Breadcrumb */}
        <nav className="mb-6" aria-label="Breadcrumb">
          <BackLink to={ROUTES.home}>Home</BackLink>
        </nav>

        {/* Profile Header — Two-column desktop, stacked mobile */}
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-8 mb-10">
          {/* Left: Profile Card */}
          <div className="lg:col-span-1">
            <div className="card p-6">
              <div className="flex items-center gap-4 mb-4">
                <Avatar src={booster.discord_avatar} name={booster.discord_username} className="w-20 h-20 text-3xl" />
                <div className="min-w-0">
                  <h1 className="text-xl font-bold break-words">{booster.discord_username}</h1>
                  <div className="flex flex-wrap items-center gap-2 mt-1">
                    <StatusBadge kind="booster" status={availability(booster.is_available)} />
                    {isNewBooster && (
                      <span className="px-2 py-0.5 bg-blue-500/20 text-blue-400 text-xs rounded">New Booster</span>
                    )}
                  </div>
                </div>
              </div>

              {booster.booster_bio && (
                <p className="text-gray-300 text-sm mb-4">{booster.booster_bio}</p>
              )}

              {booster.booster_specialties.length > 0 && (
                <div className="flex flex-wrap gap-2 mb-4">
                  {booster.booster_specialties.map((specialty, index) => (
                    <span
                      key={index}
                      className="px-2 py-1 bg-wow-accent/30 text-wow-gold text-xs rounded"
                    >
                      {categoryName(specialty)}
                    </span>
                  ))}
                </div>
              )}
            </div>
          </div>

          {/* Right: Stats */}
          <div className="lg:col-span-2">
            <StatCards>
              <StatCard label="Orders Completed" value={formatCount(booster.total_completed)} />
              <StatCard label="Average Rating" value={booster.average_rating?.toFixed(1)} />
            </StatCards>
          </div>
        </div>

        {/* Badges & Trust Score */}
        {(booster.badges?.length > 0 || booster.trust_score !== null) && (
          <div className="mb-10">
            <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 mb-4">
              <h2 className="text-xl font-bold">Trust & Achievements</h2>
              {booster.trust_score !== null && (
                <div className="flex items-center gap-2">
                  <span className="text-sm text-gray-400 whitespace-nowrap">Trust Score</span>
                  <TrustScoreBreakdown score={booster.trust_score} breakdown={booster.trust_breakdown} />
                </div>
              )}
              {booster.trust_score === null && booster.total_completed < 5 && (
                <span className="text-sm text-gray-400 italic">The trust score starts after 5 completed orders</span>
              )}
            </div>
            {booster.badges?.length > 0 && (
              <div className="flex flex-wrap gap-2">
                {booster.badges.map((badge) => (
                  <BoosterBadge key={badge.key} badge={badge} />
                ))}
              </div>
            )}
          </div>
        )}

        {/* Reviews Section */}
        <section>
          <h2 className="text-xl font-bold mb-4">
            Reviews
            {reviewsResponse && reviewsResponse.total > 0 && (
              <span className="text-gray-400 font-normal text-base ml-2">
                ({reviewsResponse.total})
              </span>
            )}
          </h2>

          {reviewsQuery.isLoading ? (
            <div className="text-center py-8">
              <InfinityLoader size="md" color="gold" />
              <p className="text-gray-400 mt-2">Loading reviews...</p>
            </div>
          ) : reviewsQuery.isLoadingError ? (
            <FailedQuery query={reviewsQuery} what="the reviews" />
          ) : isNewBooster ? (
            <div className="card p-8 text-center">
              <p className="text-gray-400">No reviews yet: this booster is just getting started</p>
            </div>
          ) : !reviewsResponse || reviewsResponse.reviews.length === 0 ? (
            <div className="card p-8 text-center">
              <p className="text-gray-400">No reviews yet for this booster</p>
            </div>
          ) : (
            <>
              <div className="space-y-4">
                {reviewsResponse.reviews.map((review) => (
                  <ReviewCard key={review.id} review={review} />
                ))}
              </div>
              <PreviousNext page={page} size={reviewsResponse.page_size} total={reviewsResponse.total} what="review" onPage={handlePageChange} />
            </>
          )}
        </section>
      </div>
    </main>
  )
}

export default BoosterProfile
