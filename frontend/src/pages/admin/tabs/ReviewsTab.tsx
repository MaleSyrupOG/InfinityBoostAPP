import Avatar from '../../../components/Avatar'
import EmptyState from '../../../components/EmptyState'
import StarRating from '../../../components/StarRating'
import { useEffect, useState } from 'react'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useAsked } from '../../../hooks/useAsked'
import { useAuth } from '../../../context/AuthContext'
import { hasRole } from '../../../services/api/auth'
import { adminApi, AdminReview } from '../../../services/api'
import OrderLink from '../../../components/admin/OrderLink'
import PageHead from '../../../components/admin/PageHead'
import { ConfirmAction, DetailRow, Pages, SlidePanel, useToast } from '../../../components/admin/shared'
import { DetailsButton } from '../../../components/admin/shared/DataTable'
import { lastPage } from '../../../components/admin/shared/Pages'
import BlockTitle from '../../../components/ui/BlockTitle'
import { FailedQuery } from '../../../components/ui/QueryError'
import { pressed } from '../../../components/ui/RowCard'
import StatCard, { StatCards } from '../../../components/ui/StatCard'
import StatusBadge from '../../../components/ui/StatusBadge'
import { apiReason } from '../../../utils/apiError'
import { counted as howMany, formatDate, formatPercent } from '../../../utils/format'

/** Who can read it. */
const Visibility = ({ review: { hidden, is_public } }: { review: AdminReview }) => <StatusBadge kind="review" status={hidden ? 'hidden' : is_public ? 'public' : 'private'} />

/** What was reviewed: "WOW-0026 · Mythic+ 10". */
const Reviewed = ({ review: { order_number, order_id, service_name } }: { review: AdminReview }) => (
  <>{order_number && <><OrderLink number={order_number} id={order_id} /> · </>}{service_name}</>
)
/** Whom it is about. In a team it is of all of them. */
const ofWhom = ({ team_size }: AdminReview) => (team_size > 1 ? `Team of ${team_size}, led by` : 'Booster')

/** What hiding a review changes, or showing it again. */
function whatChanges({ hidden, is_public, comment, booster_name, customer_name, team_size }: AdminReview): string {
  const isTeam = team_size > 1, whose = isTeam ? `the team of ${team_size}` : booster_name
  const averages = isTeam ? 'averages' : 'average'
  // Home has only the ones that say something
  const places = [comment?.trim() && 'Home', booster_name && `the ${isTeam ? 'profiles' : 'profile'} of ${whose}`].filter(Boolean)
  const reads = !is_public ? 'Its customer left it private, so nobody reads it now'
    : hidden ? `Anybody can read it again in ${places.join(' and in ') || 'the website'}` : `Nobody reads it in ${places.join(' nor in ') || 'the website'}`
  const counts = hidden ? 'it counts' : 'it does not count'
  const says = !booster_name ? `${reads}.` : is_public ? `${reads}, and ${counts} in their ${averages}.` : `${reads}, and ${counts} in the ${averages} of ${whose}.`
  return hidden ? says : `${says} ${customer_name} still reads it as theirs. You can show it again.`
}

export default function ReviewsTab() {
  const { user, isAuthenticated } = useAuth()
  const { addToast } = useToast()
  const queryClient = useQueryClient()
  const [openId, setOpenId] = useState<string | null>(null)
  const [isAsking, setIsAsking] = useState(false)

  const { asked, forApi: { page, page_size }, ask } = useAsked()

  const reviewsQuery = useQuery({
    queryKey: ['admin-reviews', page, page_size],
    queryFn: () => adminApi.getReviews({ page, page_size }),
    enabled: isAuthenticated && hasRole(user, 'admin'),
    placeholderData: keepPreviousData,
  })
  const { data: reviewsData, isLoading: reviewsLoading } = reviewsQuery

  // Before the first one there is nothing to count: a zero would be the worst average there is
  const stats = reviewsData?.data?.stats?.total_reviews ? reviewsData.data.stats : null
  const counted = Object.values(stats?.rating_distribution ?? {}).reduce((sum, count) => sum + count, 0)
  const reviews: AdminReview[] = reviewsData?.data?.reviews || []
  const total = reviewsData?.data?.total ?? 0
  const selectedReview = reviews.find(({ id }) => id === openId)
  const isHidden = !!selectedReview?.hidden, change = isHidden ? 'Show Review' : 'Hide Review'

  const hide = useMutation({
    mutationFn: ({ id, hidden }: AdminReview) => adminApi.setReviewHidden(id, !hidden),
    onSuccess: async (_, { hidden }) => {
      // Home and the profiles are in this same page of the browser
      for (const key of ['public-reviews-marquee', 'boosters', 'booster-reviews', 'booster']) void queryClient.invalidateQueries({ queryKey: [key] })
      await queryClient.invalidateQueries({ queryKey: ['admin-reviews'] })
      addToast({ type: 'success', title: hidden ? 'Review shown' : 'Review hidden' })
    },
    onError: (error) => addToast({ type: 'error', title: isHidden ? 'Failed to show the review' : 'Failed to hide the review', message: apiReason(error, 'Try again.') }),
    onSettled: () => setIsAsking(false),
  })

  // The page of an address may not be there any more
  const last = lastPage(total, asked.size), isBeyond = total > 0 && !reviewsQuery.isPlaceholderData && asked.page > last
  useEffect(() => {
    if (isBeyond) ask({ page: last })
  }, [isBeyond, ask, last])

  return (
    <div className="space-y-4 sm:space-y-6">
      <PageHead />

      {(reviewsLoading || stats) && (
        <StatCards className="lg:grid-cols-3 2xl:grid-cols-6">
          <StatCard label="Total Reviews" value={stats?.total_reviews} color="text-wow-gold" />
          <StatCard label="Average Rating" value={stats?.average_rating?.toFixed(1)} color="text-wow-gold" />
          <StatCard label="Communication" value={stats?.average_communication?.toFixed(1)} />
          <StatCard label="Speed" value={stats?.average_speed?.toFixed(1)} />
          <StatCard label="Skill" value={stats?.average_skill?.toFixed(1)} />
          <StatCard label="Would Recommend" value={stats && stats.recommend_rate !== null ? formatPercent(stats.recommend_rate) : undefined} note="of those who answered" />
        </StatCards>
      )}

      {/* Rating Distribution */}
      {stats?.rating_distribution && (
        <div className="card p-4 sm:p-6">
          <BlockTitle>Rating Distribution</BlockTitle>
          <div className="space-y-2">
            {[5, 4, 3, 2, 1].map((rating) => {
              const count = stats.rating_distribution[rating] || 0
              const percentage = counted && (count / counted) * 100
              return (
                <div key={rating} className="flex items-center gap-3">
                  <div className="w-14 text-sm text-gray-400 whitespace-nowrap">{howMany(rating, 'star')}</div>
                  <div className="flex-1 bg-gray-700 rounded-full h-4">
                    <div
                      className="bg-wow-gold h-4 rounded-full transition-all"
                      style={{ width: `${percentage}%` }}
                    />
                  </div>
                  <div className="w-12 text-sm text-gray-400 text-right">{count}</div>
                </div>
              )
            })}
          </div>
        </div>
      )}

      {/* Reviews List */}
      <div className="card p-4 sm:p-6">
        {reviewsLoading ? (
          <div className="space-y-4">
            {[...Array(4)].map((_, i) => (
              <div key={i} className="bg-wow-accent rounded-lg p-4 animate-pulse">
                <div className="flex items-center gap-3 mb-3">
                  <div className="w-10 h-10 bg-wow-accent/50 rounded-full" />
                  <div>
                    <div className="h-4 w-28 bg-wow-accent/50 rounded mb-1" />
                    <div className="h-3 w-40 bg-wow-accent/30 rounded" />
                  </div>
                </div>
                <div className="h-4 w-full bg-wow-accent/30 rounded mb-2" />
                <div className="h-4 w-3/4 bg-wow-accent/20 rounded" />
              </div>
            ))}
          </div>
        ) : reviewsQuery.isLoadingError ? (
          <FailedQuery query={reviewsQuery} what="the reviews" />
        ) : reviews.length === 0 ? (
          <EmptyState variant="generic" title="No Reviews Yet" />
        ) : (
          <div aria-busy={reviewsQuery.isPlaceholderData} className={`space-y-4 ${reviewsQuery.isPlaceholderData ? 'opacity-60 transition-opacity' : ''}`}>
            {reviews.map((review) => (
              <div
                key={review.id}
                className="bg-wow-accent rounded-lg p-4 cursor-pointer hover:bg-wow-accent/80 transition-colors"
                onClick={pressed(() => setOpenId(review.id))}
              >
                {/* On a tablet the menu of the panel takes a third of the screen: the stars go under the name, as on a phone */}
                <div className="flex flex-col sm:flex-row md:flex-col lg:flex-row sm:items-start md:items-stretch lg:items-start justify-between gap-3 mb-3">
                  <div className="flex items-center gap-3 min-w-0">
                    <Avatar src={review.customer_avatar} name={review.customer_name} className="w-10 h-10" />
                    <div className="min-w-0 break-words">
                      <div className="font-medium">{review.customer_name}</div>
                      <div className="text-xs text-gray-400"><Reviewed review={review} /></div>
                    </div>
                  </div>
                  <div className="flex items-center justify-between gap-2 sm:shrink-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <StarRating rating={review.rating} />
                      {review.updated_at && <StatusBadge kind="review" status="edited" />}
                      <Visibility review={review} />
                    </div>
                    <DetailsButton onClick={() => setOpenId(review.id)} />
                  </div>
                </div>

                {review.comment && (
                  <p className="text-gray-300 text-sm bg-midnight-void/50 rounded p-3 mb-3 line-clamp-2">
                    &ldquo;{review.comment}&rdquo;
                  </p>
                )}

                <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-gray-400">
                  <div className="flex items-center gap-2 min-w-0">
                    {review.booster_name && (
                      <>
                        <span>{ofWhom(review)}</span>
                        <Avatar src={review.booster_avatar} name={review.booster_name} className="w-6 h-6 text-xs" />
                        <span className="text-white min-w-0 break-words">{review.booster_name}</span>
                      </>
                    )}
                  </div>
                  <div>
                    {formatDate(review.created_at)}
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
        {total > 0 && <Pages total={total} page={asked.page} size={asked.size} onPage={(page) => ask({ page })} />}
      </div>

      {/* Review Detail SlidePanel */}
      <SlidePanel
        isOpen={!!selectedReview}
        onClose={() => setOpenId(null)}
        title="Review Detail"
        width="lg"
        footer={selectedReview?.is_about_them ? (
          <p className="text-sm text-gray-400">You did this order, or led it, so another admin hides its review or shows it again.</p>
        ) : (
          <button type="button" onClick={() => setIsAsking(true)} className={`${isHidden ? 'btn-primary' : 'btn-secondary'} w-full text-sm`}>
            {change}
          </button>
        )}
      >
        {selectedReview && (
          <div className="space-y-5">
            {/* Customer Info */}
            <div className="flex items-center gap-3">
              <Avatar src={selectedReview.customer_avatar} name={selectedReview.customer_name} className="w-12 h-12 text-lg" />
              <div className="min-w-0 break-words">
                <div className="font-bold text-white">{selectedReview.customer_name}</div>
                <div className="text-sm text-gray-400"><Reviewed review={selectedReview} /></div>
              </div>
            </div>

            <div className="space-y-3">
              <DetailRow label="Overall Rating"><StarRating rating={selectedReview.rating} /></DetailRow>
              {([['Communication', selectedReview.communication_rating], ['Speed', selectedReview.speed_rating], ['Skill', selectedReview.skill_rating]] as const).map(([name, rating]) => (
                rating && <DetailRow key={name} label={name} value={`${rating} of 5`} />
              ))}
              {selectedReview.would_recommend !== null && <DetailRow label="Would Recommend" value={selectedReview.would_recommend ? 'Yes' : 'No'} />}
              {selectedReview.booster_name && (
                <DetailRow label={ofWhom(selectedReview)}>
                  <span className="flex items-center gap-2 min-w-0 text-sm text-white">
                    <Avatar src={selectedReview.booster_avatar} name={selectedReview.booster_name} className="w-6 h-6 text-xs" />
                    <span className="min-w-0 break-words">{selectedReview.booster_name}</span>
                  </span>
                </DetailRow>
              )}
              <DetailRow label="Visibility">
                <span className="text-right">
                  <Visibility review={selectedReview} />
                  {selectedReview.hidden && (
                    <span className="block mt-1 text-xs text-gray-400 break-words">by {selectedReview.hidden.by}, {formatDate(selectedReview.hidden.at)}</span>
                  )}
                </span>
              </DetailRow>
              <DetailRow label="Date" value={formatDate(selectedReview.created_at)} />
              {selectedReview.updated_at && <DetailRow label="Last Edited" value={formatDate(selectedReview.updated_at)} />}
            </div>

            {selectedReview.comment && (
              <div>
                <h3 className="text-sm text-gray-400 mb-1">Comment</h3>
                <p className="text-gray-300 text-sm bg-midnight-deep rounded-lg p-3 break-words">&ldquo;{selectedReview.comment}&rdquo;</p>
              </div>
            )}
          </div>
        )}
      </SlidePanel>

      <ConfirmAction
        isOpen={isAsking && !!selectedReview}
        title={isHidden ? 'Show this review again?' : 'Hide this review?'}
        message={selectedReview ? whatChanges(selectedReview) : ''}
        confirmLabel={change}
        variant="warning"
        isPending={hide.isPending}
        onConfirm={() => selectedReview && hide.mutate(selectedReview)}
        onCancel={() => setIsAsking(false)}
      />
    </div>
  )
}
