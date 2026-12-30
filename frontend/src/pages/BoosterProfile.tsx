import { useParams, useSearchParams, Link } from 'react-router'
import { useQuery } from '@tanstack/react-query'
import { customerApi, specialtyName, BoosterProfile as BoosterProfileType, BoosterReviewsResponse, Review } from '../services/api'
import InfinityLoader from '../components/InfinityLoader'
import { SEO } from '../components/SEO'
import StarRating from '../components/StarRating'
import BoosterBadge from '../components/BoosterBadge'
import TrustScoreBreakdown from '../components/TrustScoreBreakdown'
import { utcDate } from '../utils/format'

interface ReviewCardProps {
  review: Review
}

function ReviewCard({ review }: ReviewCardProps) {
  const date = utcDate(review.created_at).toLocaleDateString('en-US', {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
  })

  return (
    <div className="card p-5">
      <div className="flex items-start justify-between mb-3">
        <div>
          <div className="font-medium">{review.customer_name}</div>
          <div className="text-sm text-gray-400">
            {review.service_name}{review.team_size > 1 && ` · For a team of ${review.team_size}`}
          </div>
        </div>
        <StarRating rating={review.rating} />
      </div>

      {review.is_verified && (
        <span className="text-xs text-green-400 flex items-center gap-1 mb-2">
          <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2.5}>
            <path strokeLinecap="round" strokeLinejoin="round" d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" />
          </svg>
          Verified Purchase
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

      <div className="flex items-center justify-between text-sm text-gray-500">
        <span>{date}</span>
        {review.would_recommend && (
          <span className="text-green-400">👍 Would recommend</span>
        )}
      </div>
    </div>
  )
}

interface PaginationProps {
  page: number
  totalPages: number
  onPageChange: (page: number) => void
}

function Pagination({ page, totalPages, onPageChange }: PaginationProps) {
  if (totalPages <= 1) return null

  const pages: number[] = []
  const start = Math.max(1, page - 2)
  const end = Math.min(totalPages, page + 2)
  for (let i = start; i <= end; i++) {
    pages.push(i)
  }

  return (
    <nav className="flex items-center justify-center gap-2 mt-6" aria-label="Reviews pagination">
      <button
        onClick={() => onPageChange(page - 1)}
        disabled={page <= 1}
        className="px-3 py-2 rounded-lg bg-gray-800 text-gray-300 hover:bg-gray-700 disabled:opacity-40 disabled:cursor-not-allowed min-h-[44px] min-w-[44px] transition-colors"
        aria-label="Previous page"
      >
        ←
      </button>

      {pages.map((p) => (
        <button
          key={p}
          onClick={() => onPageChange(p)}
          aria-current={p === page ? 'page' : undefined}
          className={`px-3 py-2 rounded-lg min-h-[44px] min-w-[44px] transition-colors ${
            p === page
              ? 'bg-wow-gold text-black font-bold'
              : 'bg-gray-800 text-gray-300 hover:bg-gray-700'
          }`}
        >
          {p}
        </button>
      ))}

      <button
        onClick={() => onPageChange(page + 1)}
        disabled={page >= totalPages}
        className="px-3 py-2 rounded-lg bg-gray-800 text-gray-300 hover:bg-gray-700 disabled:opacity-40 disabled:cursor-not-allowed min-h-[44px] min-w-[44px] transition-colors"
        aria-label="Next page"
      >
        →
      </button>
    </nav>
  )
}

function BoosterProfile() {
  const { id } = useParams<{ id: string }>()
  const [searchParams, setSearchParams] = useSearchParams()

  const rawPage = Number(searchParams.get('page') || '1')
  const page = Number.isFinite(rawPage) && rawPage >= 1 ? Math.floor(rawPage) : 1

  const { data: profileData, isLoading: profileLoading, error: profileError } = useQuery({
    queryKey: ['booster', id],
    queryFn: () => customerApi.getBooster(id!),
    enabled: !!id,
  })

  const { data: reviewsData, isLoading: reviewsLoading } = useQuery({
    queryKey: ['booster-reviews', id, page],
    queryFn: () => customerApi.getBoosterReviews(id!, page),
    enabled: !!id,
  })

  const booster: BoosterProfileType | undefined = profileData?.data
  const reviewsResponse: BoosterReviewsResponse | undefined = reviewsData?.data
  const totalPages = reviewsResponse ? Math.ceil(reviewsResponse.total / reviewsResponse.page_size) : 0

  const handlePageChange = (newPage: number) => {
    const params = new URLSearchParams(searchParams)
    if (newPage === 1) {
      params.delete('page')
    } else {
      params.set('page', String(newPage))
    }
    setSearchParams(params, { replace: true })
  }

  if (profileLoading) {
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

  if (profileError || !booster) {
    return (
      <div className="py-12">
        <div className="container mx-auto px-4">
          <div className="text-center">
            <div className="text-6xl mb-4">😕</div>
            <h1 className="text-xl font-bold mb-2">Booster Not Found</h1>
            <p className="text-gray-400 mb-4">
              This booster profile doesn't exist or has been removed.
            </p>
            <Link to="/" className="btn-primary min-h-[44px] inline-flex items-center">
              Back to Home
            </Link>
          </div>
        </div>
      </div>
    )
  }

  const isNewBooster = booster.total_completed === 0

  const boosterJsonLd: Record<string, unknown> = {
    "@context": "https://schema.org",
    "@type": "Person",
    "name": booster.discord_username,
    ...(booster.booster_specialties.length > 0 ? { "knowsAbout": booster.booster_specialties.map(specialtyName) } : {}),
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
          <Link
            to="/"
            className="text-gray-400 hover:text-wow-gold transition-colors min-h-[44px] inline-flex items-center"
          >
            ← Back to Home
          </Link>
        </nav>

        {/* Profile Header — Two-column desktop, stacked mobile */}
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-8 mb-10">
          {/* Left: Profile Card */}
          <div className="lg:col-span-1">
            <div className="card p-6">
              <div className="flex items-center gap-4 mb-4">
                {booster.discord_avatar ? (
                  <img
                    src={booster.discord_avatar}
                    alt=""
                    className="w-20 h-20 rounded-full flex-shrink-0"
                  />
                ) : (
                  <div className="w-20 h-20 rounded-full bg-gray-700 flex items-center justify-center text-3xl flex-shrink-0">
                    🎮
                  </div>
                )}
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <h1 className="text-xl font-bold truncate">{booster.discord_username}</h1>
                    <span
                      className={`w-3 h-3 rounded-full flex-shrink-0 ${
                        booster.is_available ? 'bg-green-500' : 'bg-gray-500'
                      }`}
                      title={booster.is_available ? 'Available' : 'Busy'}
                    />
                  </div>
                  {isNewBooster ? (
                    <span className="inline-block mt-1 px-2 py-0.5 bg-blue-500/20 text-blue-400 text-sm rounded">
                      New Booster
                    </span>
                  ) : (
                    <div className="flex items-center gap-2 mt-1">
                      <span className="text-wow-gold text-lg">★</span>
                      <span className="font-bold text-lg">
                        {booster.average_rating !== null ? booster.average_rating.toFixed(1) : 'N/A'}
                      </span>
                    </div>
                  )}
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
                      {specialtyName(specialty)}
                    </span>
                  ))}
                </div>
              )}
            </div>
          </div>

          {/* Right: Stats */}
          <div className="lg:col-span-2">
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
              <div className="card p-4 text-center">
                <div className="text-2xl font-bold text-wow-gold">{booster.total_completed}</div>
                <div className="text-sm text-gray-400 mt-1">Orders Completed</div>
              </div>
              <div className="card p-4 text-center">
                <div className="text-2xl font-bold text-wow-gold">
                  {booster.average_rating !== null ? booster.average_rating.toFixed(1) : 'N/A'}
                </div>
                <div className="text-sm text-gray-400 mt-1">Avg Rating</div>
              </div>
              <div className="card p-4 text-center">
                <div className="text-2xl font-bold text-wow-gold">
                  {booster.booster_specialties.length}
                </div>
                <div className="text-sm text-gray-400 mt-1">Specialties</div>
              </div>
              <div className="card p-4 text-center">
                <div className="text-2xl font-bold text-gray-500">N/A</div>
                <div className="text-sm text-gray-400 mt-1">Response Time</div>
              </div>
            </div>

            <div className="mt-4">
              <span
                className={`inline-block px-3 py-1.5 rounded text-sm font-medium ${
                  booster.is_available
                    ? 'bg-green-500/20 text-green-400'
                    : 'bg-gray-500/20 text-gray-400'
                }`}
              >
                {booster.is_available ? 'Available Now' : 'Currently Busy'}
              </span>
            </div>
          </div>
        </div>

        {/* Badges & Trust Score */}
        {(booster.badges?.length > 0 || booster.trust_score !== null) && (
          <div className="mb-10">
            <div className="flex items-center justify-between mb-4">
              <h2 className="text-xl font-bold">Trust & Achievements</h2>
              {booster.trust_score !== null && (
                <div className="flex items-center gap-2">
                  <span className="text-sm text-gray-400">Trust Score</span>
                  <TrustScoreBreakdown score={booster.trust_score} breakdown={booster.trust_breakdown} />
                </div>
              )}
              {booster.trust_score === null && booster.total_completed < 5 && (
                <span className="text-sm text-gray-500 italic">New Booster — score builds after 5 completions</span>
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

          {reviewsLoading ? (
            <div className="text-center py-8">
              <InfinityLoader size="md" color="gold" />
              <p className="text-gray-400 mt-2">Loading reviews...</p>
            </div>
          ) : isNewBooster ? (
            <div className="card p-8 text-center">
              <div className="text-4xl mb-3">🌟</div>
              <p className="text-gray-400">
                No reviews yet — this booster is just getting started!
              </p>
            </div>
          ) : !reviewsResponse || reviewsResponse.reviews.length === 0 ? (
            <div className="card p-8 text-center">
              <p className="text-gray-400">No reviews yet for this booster.</p>
            </div>
          ) : (
            <>
              <div className="space-y-4">
                {reviewsResponse.reviews.map((review) => (
                  <ReviewCard key={review.id} review={review} />
                ))}
              </div>
              <Pagination
                page={page}
                totalPages={totalPages}
                onPageChange={handlePageChange}
              />
            </>
          )}
        </section>
      </div>
    </main>
  )
}

export default BoosterProfile
