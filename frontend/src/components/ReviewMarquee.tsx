import { Star } from 'lucide-react'
import { useQuery } from '@tanstack/react-query'
import { customerApi, Review } from '../services/api'

/** With fewer, going round would show the same ones again next to each other. */
const ENOUGH_TO_GO_ROUND = 5

function Card({ review, isCopy = false, className }: { review: Review; isCopy?: boolean; className: string }) {
  return (
    <li aria-hidden={isCopy || undefined} className={`bg-wow-card border border-midnight-purple/30 rounded-xl p-4 shadow-lg ${className}`}>
      <div className="flex text-wow-gold mb-2" role="img" aria-label={`${review.rating} of 5 stars`}>
        {[1, 2, 3, 4, 5].map((star) => (
          <Star key={star} size={14} fill={star <= review.rating ? 'currentColor' : 'none'} />
        ))}
      </div>
      {review.is_verified && (
        <span className="text-xs text-green-400 flex items-center gap-1 mb-1">
          <svg className="w-3 h-3" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2.5}>
            <path strokeLinecap="round" strokeLinejoin="round" d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" />
          </svg>
          Verified
        </span>
      )}
      <p className="text-midnight-silver/90 text-sm italic mb-3 line-clamp-5 break-words">"{review.comment}"</p>
      <p className="text-wow-gold/80 text-xs font-bold break-words">- {review.customer_name}</p>
    </li>
  )
}

/** What customers wrote in their reviews. Until somebody writes one there is nothing here. */
export default function ReviewMarquee() {
  const { data } = useQuery({
    queryKey: ['public-reviews-marquee'],
    queryFn: async () => (await customerApi.getPublicReviews(20, true)).data as Review[],
    staleTime: 60_000,
    refetchInterval: 60_000,
  })
  const reviews = Array.isArray(data) ? data : []
  if (reviews.length === 0) return null

  return (
    <section aria-label="Reviews" className="w-full overflow-hidden bg-midnight-deep/50 py-6 border-y border-midnight-purple/20 backdrop-blur-sm">
      {reviews.length < ENOUGH_TO_GO_ROUND ? (
        <ul className="container mx-auto px-4 flex flex-wrap justify-center gap-4">
          {reviews.map((review) => <Card key={review.id} review={review} className="w-full sm:w-80" />)}
        </ul>
      ) : (
        // Four times, so that the end of one round is the beginning of the next
        <ul className="flex w-max animate-marquee">
          {[0, 1, 2, 3].flatMap((round) => reviews.map((review) => (
            <Card key={`${round}-${review.id}`} review={review} isCopy={round > 0} className="flex-shrink-0 w-80 mx-4" />
          )))}
        </ul>
      )}
    </section>
  )
}
