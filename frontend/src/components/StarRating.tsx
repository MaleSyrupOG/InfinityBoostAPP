interface StarRatingProps {
  rating: number
}

function StarRating({ rating }: StarRatingProps) {
  return (
    <div className="flex space-x-0.5" role="img" aria-label={`${rating} of 5 stars`}>
      {[1, 2, 3, 4, 5].map((star) => (
        <span
          key={star}
          className={star <= rating ? 'text-wow-gold' : 'text-gray-500'}
        >
          ★
        </span>
      ))}
    </div>
  )
}

interface StarRatingNumericProps {
  rating: number | null
}

function StarRatingNumeric({ rating }: StarRatingNumericProps) {
  if (rating === null) return <span className="text-gray-500 text-sm">No ratings yet</span>

  return (
    <div className="flex items-center space-x-1">
      <span className="text-wow-gold text-lg">★</span>
      <span className="font-bold">{rating.toFixed(1)}</span>
    </div>
  )
}

export { StarRating, StarRatingNumeric }
export default StarRating
