import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'
import { customerApi, Review } from '../services/api'
import StarRating from './StarRating'
import { utcDate } from '../utils/format'

function Reviews() {
  const { data: reviews, isLoading } = useQuery({
    queryKey: ['public-reviews'],
    queryFn: async () => {
      const res = await customerApi.getPublicReviews(10)
      return res.data as Review[]
    },
  })

  const formatDate = (dateString: string) => {
    return utcDate(dateString).toLocaleDateString('en-US', {
      month: 'short',
      day: 'numeric',
      year: 'numeric',
    })
  }

  if (isLoading) {
    return (
      <div className="text-center py-8 text-gray-400">Loading reviews...</div>
    )
  }

  if (!reviews?.length) {
    return (
      <div className="text-center py-8 text-gray-400">
        No reviews yet. Be the first to leave one!
      </div>
    )
  }

  return (
    <div className="space-y-4">
      {reviews.map((review) => (
        <div key={review.id} className="card">
          <div className="flex items-start justify-between mb-3">
            <div>
              <div className="font-medium">{review.customer_name}</div>
              <div className="text-sm text-gray-400">{review.service_name}</div>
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
          <div className="flex items-center justify-between text-sm text-gray-500">
            <span>{formatDate(review.created_at)}</span>
            {review.booster_name && review.booster_id ? (
              <Link
                to={`/boosters/${review.booster_id}`}
                className="text-wow-gold hover:underline"
              >
                Booster: {review.booster_name}
              </Link>
            ) : review.booster_name ? (
              <span>Booster: {review.booster_name}</span>
            ) : null}
          </div>
        </div>
      ))}
    </div>
  )
}

export default Reviews
