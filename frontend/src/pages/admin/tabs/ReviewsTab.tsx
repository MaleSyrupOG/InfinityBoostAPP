import { useQuery } from '@tanstack/react-query'
import { useAuth } from '../../../context/AuthContext'
import { adminApi, AdminReview } from '../../../services/api'

export default function ReviewsTab() {
  const { user, isAuthenticated } = useAuth()

  const { data: reviewsData, isLoading: reviewsLoading } = useQuery({
    queryKey: ['admin-reviews'],
    queryFn: () => adminApi.getReviews(),
    enabled: isAuthenticated && user?.role === 'admin',
  })

  return (
    <div className="space-y-4 sm:space-y-6">
      {/* Review Stats */}
      {reviewsData?.data?.stats && (
        <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-3 sm:gap-4">
          <div className="card p-4 sm:p-6">
            <div className="text-lg sm:text-2xl font-bold text-wow-gold">
              {reviewsData.data.stats.total_reviews}
            </div>
            <div className="text-gray-400 text-xs sm:text-sm">Total Reviews</div>
          </div>
          <div className="card p-4 sm:p-6">
            <div className="text-lg sm:text-2xl font-bold text-yellow-400">
              {reviewsData.data.stats.average_rating.toFixed(1)}
            </div>
            <div className="text-gray-400 text-xs sm:text-sm">Avg Rating</div>
          </div>
          <div className="card p-4 sm:p-6">
            <div className="text-lg sm:text-2xl font-bold text-blue-400">
              {reviewsData.data.stats.average_communication.toFixed(1)}
            </div>
            <div className="text-gray-400 text-xs sm:text-sm">Communication</div>
          </div>
          <div className="card p-4 sm:p-6">
            <div className="text-lg sm:text-2xl font-bold text-green-400">
              {reviewsData.data.stats.average_speed.toFixed(1)}
            </div>
            <div className="text-gray-400 text-xs sm:text-sm">Speed</div>
          </div>
          <div className="card p-4 sm:p-6">
            <div className="text-lg sm:text-2xl font-bold text-purple-400">
              {reviewsData.data.stats.average_skill.toFixed(1)}
            </div>
            <div className="text-gray-400 text-xs sm:text-sm">Skill</div>
          </div>
          <div className="card p-4 sm:p-6">
            <div className="text-lg sm:text-2xl font-bold text-green-400">
              {reviewsData.data.stats.recommend_rate.toFixed(0)}%
            </div>
            <div className="text-gray-400 text-xs sm:text-sm">Would Recommend</div>
          </div>
        </div>
      )}

      {/* Rating Distribution */}
      {reviewsData?.data?.stats?.rating_distribution && (
        <div className="card p-4 sm:p-6">
          <h3 className="text-base sm:text-lg font-bold mb-4">Rating Distribution</h3>
          <div className="space-y-2">
            {[5, 4, 3, 2, 1].map((rating) => {
              const count = reviewsData.data.stats.rating_distribution[rating] || 0
              const total = reviewsData.data.stats.total_reviews || 1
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
          <div className="text-center py-8 text-gray-400">Loading...</div>
        ) : (
          <div className="space-y-4">
            {(reviewsData?.data?.reviews || []).map((review: AdminReview) => (
              <div key={review.id} className="bg-wow-accent rounded-lg p-4">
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
                    <span className={`text-xs px-2 py-1 rounded ${
                      review.is_public ? 'bg-green-500/20 text-green-400' : 'bg-gray-600/20 text-gray-400'
                    }`}>
                      {review.is_public ? 'Public' : 'Private'}
                    </span>
                  </div>
                </div>

                {/* Detailed Ratings */}
                {(review.communication_rating || review.speed_rating || review.skill_rating) && (
                  <div className="flex flex-wrap gap-4 mb-3 text-sm">
                    {review.communication_rating && (
                      <div className="text-gray-400">
                        Communication: <span className="text-blue-400">{review.communication_rating}/5</span>
                      </div>
                    )}
                    {review.speed_rating && (
                      <div className="text-gray-400">
                        Speed: <span className="text-green-400">{review.speed_rating}/5</span>
                      </div>
                    )}
                    {review.skill_rating && (
                      <div className="text-gray-400">
                        Skill: <span className="text-purple-400">{review.skill_rating}/5</span>
                      </div>
                    )}
                    {review.would_recommend !== null && (
                      <div className="text-gray-400">
                        Would Recommend: <span className={review.would_recommend ? 'text-green-400' : 'text-red-400'}>
                          {review.would_recommend ? 'Yes' : 'No'}
                        </span>
                      </div>
                    )}
                  </div>
                )}

                {/* Comment */}
                {review.comment && (
                  <p className="text-gray-300 text-sm bg-midnight-void/50 rounded p-3 mb-3">
                    &ldquo;{review.comment}&rdquo;
                  </p>
                )}

                {/* Booster & Date */}
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-gray-500">
                  <div className="flex items-center gap-2">
                    {review.booster_name && (
                      <>
                        <span>Booster:</span>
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
                    {new Date(review.created_at).toLocaleDateString('en-US', {
                      month: 'short',
                      day: 'numeric',
                      year: 'numeric',
                    })}
                  </div>
                </div>
              </div>
            ))}
            {(!reviewsData?.data?.reviews || reviewsData.data.reviews.length === 0) && (
              <div className="text-center py-8 text-gray-400">
                No reviews yet
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
