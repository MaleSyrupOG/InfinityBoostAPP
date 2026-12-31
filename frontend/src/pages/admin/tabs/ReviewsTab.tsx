import Avatar from '../../../components/Avatar'
import PageTitle from '../../../components/PageTitle'
import { useEffect, useState } from 'react'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useAsked } from '../../../hooks/useAsked'
import { useAuth } from '../../../context/AuthContext'
import { hasRole } from '../../../services/api/auth'
import { adminApi, AdminReview } from '../../../services/api'
import OrderLink from '../../../components/admin/OrderLink'
import { ConfirmAction, Pages, SlidePanel, useToast } from '../../../components/admin/shared'
import { lastPage } from '../../../components/admin/shared/Pages'
import { FailedQuery } from '../../../components/ui/QueryError'
import { apiReason } from '../../../utils/apiError'
import { formatDate, formatPercent } from '../../../utils/format'

/** Who can read it. */
function Visibility({ review: { hidden, is_public } }: { review: AdminReview }) {
  const [says, look] = hidden ? ['Hidden', 'bg-red-500/20 text-red-400'] : is_public ? ['Public', 'bg-green-500/20 text-green-400'] : ['Private', 'bg-gray-600/20 text-gray-400']
  return <span className={`text-xs px-2 py-1 rounded ${look}`}>{says}</span>
}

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
    onError: (error) => addToast({ type: 'error', title: isHidden ? 'The review was not shown' : 'The review was not hidden', message: apiReason(error, 'Try again') }),
    onSettled: () => setIsAsking(false),
  })

  // The page of an address may not be there any more
  const last = lastPage(total, asked.size), isBeyond = total > 0 && !reviewsQuery.isPlaceholderData && asked.page > last
  useEffect(() => {
    if (isBeyond) ask({ page: last })
  }, [isBeyond, ask, last])

  return (
    <div className="space-y-4 sm:space-y-6">
      <PageTitle />

      {/* Review Stats */}
      {reviewsLoading ? (
        <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-3 sm:gap-4">
          {[...Array(6)].map((_, i) => (
            <div key={i} className="card p-4 sm:p-6 animate-pulse">
              <div className="h-6 w-16 bg-wow-accent/50 rounded mb-2" />
              <div className="h-4 w-20 bg-wow-accent/30 rounded" />
            </div>
          ))}
        </div>
      ) : stats ? (
        <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-3 sm:gap-4">
          <div className="card p-4 sm:p-6">
            <div className="text-lg sm:text-2xl font-bold text-wow-gold">
              {stats.total_reviews}
            </div>
            <div className="text-gray-400 text-xs sm:text-sm">Total Reviews</div>
          </div>
          <div className="card p-4 sm:p-6">
            <div className="text-lg sm:text-2xl font-bold text-yellow-400">
              {stats.average_rating?.toFixed(1) ?? '—'}
            </div>
            <div className="text-gray-400 text-xs sm:text-sm">Avg Rating</div>
          </div>
          <div className="card p-4 sm:p-6">
            <div className="text-lg sm:text-2xl font-bold text-blue-400">
              {stats.average_communication?.toFixed(1) ?? '—'}
            </div>
            <div className="text-gray-400 text-xs sm:text-sm">Communication</div>
          </div>
          <div className="card p-4 sm:p-6">
            <div className="text-lg sm:text-2xl font-bold text-green-400">
              {stats.average_speed?.toFixed(1) ?? '—'}
            </div>
            <div className="text-gray-400 text-xs sm:text-sm">Speed</div>
          </div>
          <div className="card p-4 sm:p-6">
            <div className="text-lg sm:text-2xl font-bold text-purple-400">
              {stats.average_skill?.toFixed(1) ?? '—'}
            </div>
            <div className="text-gray-400 text-xs sm:text-sm">Skill</div>
          </div>
          <div className="card p-4 sm:p-6">
            <div className="text-lg sm:text-2xl font-bold text-green-400">
              {stats.recommend_rate === null ? '—' : formatPercent(stats.recommend_rate)}
            </div>
            <div className="text-gray-400 text-xs sm:text-sm">Would Recommend</div>
          </div>
        </div>
      ) : null}

      {/* Rating Distribution */}
      {stats?.rating_distribution && (
        <div className="card p-4 sm:p-6">
          <h3 className="text-base sm:text-lg font-bold mb-4">Rating Distribution</h3>
          <div className="space-y-2">
            {[5, 4, 3, 2, 1].map((rating) => {
              const count = stats.rating_distribution[rating] || 0
              const percentage = counted && (count / counted) * 100
              return (
                <div key={rating} className="flex items-center gap-3">
                  <div className="w-8 text-sm text-gray-400">{rating}</div>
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
          <div className="text-center py-8 text-gray-400">
            No reviews yet
          </div>
        ) : (
          <div aria-busy={reviewsQuery.isPlaceholderData} className={`space-y-4 ${reviewsQuery.isPlaceholderData ? 'opacity-60 transition-opacity' : ''}`}>
            {reviews.map((review) => (
              <div
                key={review.id}
                className="bg-wow-accent rounded-lg p-4 cursor-pointer hover:bg-wow-accent/80 transition-colors"
                onClick={() => setOpenId(review.id)}
              >
                <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3 mb-3">
                  <div className="flex items-center gap-3 min-w-0">
                    <Avatar src={review.customer_avatar} name={review.customer_name} className="w-10 h-10" />
                    <div className="min-w-0 break-words">
                      <div className="font-medium">{review.customer_name}</div>
                      <div className="text-xs text-gray-400">
                        Order: {review.order_number ? <OrderLink number={review.order_number} id={review.order_id} /> : 'N/A'} | {review.service_name}
                      </div>
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <div className="flex">
                      {[1, 2, 3, 4, 5].map((star) => (
                        <span key={star} className="text-lg">
                          {star <= review.rating ? '\u2B50' : '\u2606'}
                        </span>
                      ))}
                    </div>
                    <span className="text-xs px-2 py-1 rounded bg-green-500/10 text-green-400">
                      Verified
                    </span>
                    {review.updated_at && (
                      <span className="text-xs px-2 py-1 rounded bg-yellow-500/10 text-yellow-400">
                        Edited
                      </span>
                    )}
                    <Visibility review={review} />
                  </div>
                </div>

                {review.comment && (
                  <p className="text-gray-300 text-sm bg-midnight-void/50 rounded p-3 mb-3 line-clamp-2">
                    &ldquo;{review.comment}&rdquo;
                  </p>
                )}

                <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-gray-500">
                  <div className="flex items-center gap-2 min-w-0">
                    {review.booster_name && (
                      <>
                        <span>{review.team_size > 1 ? `Team of ${review.team_size}, led by` : 'Booster'}:</span>
                        <Avatar src={review.booster_avatar} name={review.booster_name} className="w-5 h-5 text-[10px]" />
                        <span className="text-blue-400 min-w-0 break-words">{review.booster_name}</span>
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
        footer={(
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
                <div className="text-sm text-gray-400">
                  Order: {selectedReview.order_number ? <OrderLink number={selectedReview.order_number} id={selectedReview.order_id} /> : 'N/A'} | {selectedReview.service_name}
                </div>
              </div>
            </div>

            {/* Overall Rating */}
            <div className="bg-wow-accent/20 rounded-lg p-4 text-center">
              <div className="flex justify-center mb-1">
                {[1, 2, 3, 4, 5].map((star) => (
                  <span key={star} className="text-2xl">
                    {star <= selectedReview.rating ? '\u2B50' : '\u2606'}
                  </span>
                ))}
              </div>
              <div className="text-sm text-gray-400">Overall Rating: {selectedReview.rating}/5</div>
            </div>

            {/* Detailed Ratings */}
            {(selectedReview.communication_rating || selectedReview.speed_rating || selectedReview.skill_rating) && (
              <div>
                <div className="text-xs text-gray-500 uppercase mb-2">Detailed Ratings</div>
                <div className="grid grid-cols-2 gap-3">
                  {selectedReview.communication_rating && (
                    <div className="bg-wow-accent/20 rounded p-3 text-center">
                      <div className="text-lg font-bold text-blue-400">{selectedReview.communication_rating}/5</div>
                      <div className="text-xs text-gray-400">Communication</div>
                    </div>
                  )}
                  {selectedReview.speed_rating && (
                    <div className="bg-wow-accent/20 rounded p-3 text-center">
                      <div className="text-lg font-bold text-green-400">{selectedReview.speed_rating}/5</div>
                      <div className="text-xs text-gray-400">Speed</div>
                    </div>
                  )}
                  {selectedReview.skill_rating && (
                    <div className="bg-wow-accent/20 rounded p-3 text-center">
                      <div className="text-lg font-bold text-purple-400">{selectedReview.skill_rating}/5</div>
                      <div className="text-xs text-gray-400">Skill</div>
                    </div>
                  )}
                  {selectedReview.would_recommend !== null && (
                    <div className="bg-wow-accent/20 rounded p-3 text-center">
                      <div className={`text-lg font-bold ${selectedReview.would_recommend ? 'text-green-400' : 'text-red-400'}`}>
                        {selectedReview.would_recommend ? 'Yes' : 'No'}
                      </div>
                      <div className="text-xs text-gray-400">Would Recommend</div>
                    </div>
                  )}
                </div>
              </div>
            )}

            {/* Comment */}
            {selectedReview.comment && (
              <div>
                <div className="text-xs text-gray-500 uppercase mb-2">Comment</div>
                <p className="text-gray-300 text-sm bg-midnight-void/50 rounded p-3">
                  &ldquo;{selectedReview.comment}&rdquo;
                </p>
              </div>
            )}

            {/* Booster Info */}
            {selectedReview.booster_name && (
              <div>
                <div className="text-xs text-gray-500 uppercase mb-2">
                  {selectedReview.team_size > 1 ? `Team of ${selectedReview.team_size}, led by` : 'Booster'}
                </div>
                <div className="flex items-center gap-2">
                  <Avatar src={selectedReview.booster_avatar} name={selectedReview.booster_name} />
                  <span className="text-blue-400 min-w-0 break-words">{selectedReview.booster_name}</span>
                </div>
              </div>
            )}

            {/* Metadata */}
            <div className="grid grid-cols-2 gap-4 text-sm">
              <div>
                <div className="text-xs text-gray-500 uppercase mb-1">Visibility</div>
                <Visibility review={selectedReview} />
                {selectedReview.hidden && (
                  <div className="mt-1.5 text-xs text-gray-400 break-words">by {selectedReview.hidden.by}, {formatDate(selectedReview.hidden.at)}</div>
                )}
              </div>
              <div>
                <div className="text-xs text-gray-500 uppercase mb-1">Date</div>
                <div className="text-gray-300">
                  {formatDate(selectedReview.created_at)}
                </div>
              </div>
              {selectedReview.updated_at && (
                <div>
                  <div className="text-xs text-gray-500 uppercase mb-1">Last Edited</div>
                  <div className="text-yellow-400">
                    {formatDate(selectedReview.updated_at)}
                  </div>
                </div>
              )}
            </div>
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
