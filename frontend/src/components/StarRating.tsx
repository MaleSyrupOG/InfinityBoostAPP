import { Star } from 'lucide-react'

interface StarRatingProps {
  rating: number
  size?: number
}

function StarRating({ rating, size = 16 }: StarRatingProps) {
  return (
    <div className="flex gap-0.5 text-wow-gold" role="img" aria-label={`${rating} of 5 stars`}>
      {[1, 2, 3, 4, 5].map((star) => (
        <Star key={star} size={size} fill={star <= rating ? 'currentColor' : 'none'} aria-hidden="true" />
      ))}
    </div>
  )
}

interface StarRatingNumericProps {
  rating: number | null
}

function StarRatingNumeric({ rating }: StarRatingNumericProps) {
  if (rating === null) return <span className="text-gray-400 text-sm">No ratings yet</span>

  return (
    <div className="flex items-center gap-1.5">
      <Star size={16} fill="currentColor" className="text-wow-gold" aria-hidden="true" />
      <span className="font-bold">{rating.toFixed(1)}</span>
    </div>
  )
}

export { StarRating, StarRatingNumeric }
export default StarRating
