import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useAuth } from '../../../context/AuthContext'
import { hasRole } from '../../../services/api/auth'
import { adminApi, AdminReview } from '../../../services/api'
import { SlidePanel } from '../../../components/admin/shared'
import { FailedQuery } from '../../../components/ui/QueryError'
import { utcDate } from '../../../utils/format'

export default function ReviewsTab() {
  const { user, isAuthenticated } = useAuth()
  const [selectedReview, setSelectedReview] = useState<AdminReview | null>(null)

  const reviewsQuery = useQuery({
    queryKey: ['admin-reviews'],
    queryFn: () => adminApi.getReviews(),
    enabled: isAuthenticated && hasRole(user, 'admin'),
  })
  const { data: reviewsData, isLoading: reviewsLoading } = reviewsQuery

  const stats = reviewsData?.data?.stats
  const reviews: AdminReview[] = reviewsData?.data?.reviews || []

  return (
    <div className="space-y-4 sm:space-y-6">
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
              {stats.average_rating.toFixed(1)}
            </div>
            <div className="text-gray-400 text-xs sm:text-sm">Avg Rating</div>
          </div>
          <div className="card p-4 sm:p-6">
            <div className="text-lg sm:text-2xl font-bold text-blue-400">
              {stats.average_communication.toFixed(1)}
            </div>
            <div className="text-gray-400 text-xs sm:text-sm">Communication</div>
          </div>
          <div className="card p-4 sm:p-6">
            <div className="text-lg sm:text-2xl font-bold text-green-400">
              {stats.average_speed.toFixed(1)}
            </div>
            <div className="text-gray-400 text-xs sm:text-sm">Speed</div>
          </div>
          <div className="card p-4 sm:p-6">
            <div className="text-lg sm:text-2xl font-bold text-purple-400">
              {stats.average_skill.toFixed(1)}
            </div>
            <div className="text-gray-400 text-xs sm:text-sm">Skill</div>
          </div>
          <div className="card p-4 sm:p-6">
            <div className="text-lg sm:text-2xl font-bold text-green-400">
              {stats.recommend_rate.toFixed(0)}%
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
              const total = stats.total_reviews || 1
              const percentage = (count / total) * 100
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
        <h2 className="text-lg sm:text-xl font-bold mb-4">Customer Feedback</h2>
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
          <div className="space-y-4">
            {reviews.map((review) => (
              <div
                key={review.id}
                className="bg-wow-accent rounded-lg p-4 cursor-pointer hover:bg-wow-accent/80 transition-colors"
                onClick={() => setSelectedReview(review)}
              >
                <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3 mb-3">
                  <div className="flex items-center gap-3">
                    {review.customer_avatar && (
                      <img
                        src={review.customer_avatar}
                        alt={review.customer_name}
                        className="w-10 h-10 rounded-full"
                      />
                    )}
                    <div>
                      <div className="font-medium">{review.customer_name}</div>
                      <div className="text-xs text-gray-400">
                        Order: {review.order_number || 'N/A'} | {review.service_name}
                      </div>
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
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
                    <span className={`text-xs px-2 py-1 rounded ${
                      review.is_public ? 'bg-green-500/20 text-green-400' : 'bg-gray-600/20 text-gray-400'
                    }`}>
                      {review.is_public ? 'Public' : 'Private'}
                    </span>
                  </div>
                </div>

                {review.comment && (
                  <p className="text-gray-300 text-sm bg-midnight-void/50 rounded p-3 mb-3 line-clamp-2">
                    &ldquo;{review.comment}&rdquo;
                  </p>
                )}

                <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-gray-500">
                  <div className="flex items-center gap-2">
                    {review.booster_name && (
                      <>
                        <span>{review.team_size > 1 ? `Team of ${review.team_size}, led by` : 'Booster'}:</span>
                        {review.booster_avatar && (
                          <img
                            src={review.booster_avatar}
                            alt={review.booster_name}
                            className="w-5 h-5 rounded-full"
                          />
                        )}
                        <span className="text-blue-400">{review.booster_name}</span>
                      </>
                    )}
                  </div>
                  <div>
                    {utcDate(review.created_at).toLocaleDateString('en-US', {
                      month: 'short',
                      day: 'numeric',
                      year: 'numeric',
                    })}
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Review Detail SlidePanel */}
      <SlidePanel
        isOpen={!!selectedReview}
        onClose={() => setSelectedReview(null)}
        title="Review Detail"
        width="lg"
      >
        {selectedReview && (
          <div className="space-y-5">
            {/* Customer Info */}
            <div className="flex items-center gap-3">
              {selectedReview.customer_avatar && (
                <img
                  src={selectedReview.customer_avatar}
                  alt={selectedReview.customer_name}
                  className="w-12 h-12 rounded-full"
                />
              )}
              <div>
                <div className="font-bold text-white">{selectedReview.customer_name}</div>
                <div className="text-sm text-gray-400">
                  Order: {selectedReview.order_number || 'N/A'} | {selectedReview.service_name}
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
                  {selectedReview.booster_avatar && (
                    <img
                      src={selectedReview.booster_avatar}
                      alt={selectedReview.booster_name}
                      className="w-8 h-8 rounded-full"
                    />
                  )}
                  <span className="text-blue-400">{selectedReview.booster_name}</span>
                </div>
              </div>
            )}

            {/* Metadata */}
            <div className="grid grid-cols-2 gap-4 text-sm">
              <div>
                <div className="text-xs text-gray-500 uppercase mb-1">Visibility</div>
                <span className={`text-xs px-2 py-1 rounded ${
                  selectedReview.is_public ? 'bg-green-500/20 text-green-400' : 'bg-gray-600/20 text-gray-400'
                }`}>
                  {selectedReview.is_public ? 'Public' : 'Private'}
                </span>
              </div>
              <div>
                <div className="text-xs text-gray-500 uppercase mb-1">Date</div>
                <div className="text-gray-300">
                  {utcDate(selectedReview.created_at).toLocaleDateString('en-US', {
                    month: 'long',
                    day: 'numeric',
                    year: 'numeric',
                  })}
                </div>
              </div>
              {selectedReview.updated_at && (
                <div>
                  <div className="text-xs text-gray-500 uppercase mb-1">Last Edited</div>
                  <div className="text-yellow-400">
                    {utcDate(selectedReview.updated_at).toLocaleDateString('en-US', {
                      month: 'long',
                      day: 'numeric',
                      year: 'numeric',
                    })}
                  </div>
                </div>
              )}
            </div>
          </div>
        )}
      </SlidePanel>
    </div>
  )
}
