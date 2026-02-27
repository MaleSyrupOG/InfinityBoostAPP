import { Star } from 'lucide-react'
import { useQuery } from '@tanstack/react-query'
import { customerApi, Review } from '../services/api'

const FALLBACK_REVIEWS = [
  { text: "insane run, done in like 20 mins. booster was super chill", author: "Korgosh - Tarren Mill", rating: 5 },
  { text: "Needed 1800 for the xmog, they got it done fast without any issues. thanks!", author: "Valerius - Area 52", rating: 5 },
  { text: "very legit, paid gold and got my aotc in no time ty", author: "Zarok - Draenor", rating: 5 },
  { text: "fast response, got invite quickly. smooth +10 run overall", author: "Melantha - Kazzak", rating: 5 },
  { text: "good service, bought leveling for my alt and woke up to a 80 char ready for heroics. recommended", author: "Rynok - Twisting Nether", rating: 5 },
]

const MIN_LIVE_REVIEWS = 5

interface MarqueeReview {
  text: string
  author: string
  rating: number
}

function toMarqueeReviews(reviews: Review[]): MarqueeReview[] {
  return reviews.map((r) => ({
    text: r.comment || '',
    author: r.customer_name,
    rating: r.rating,
  })).filter((r) => r.text.length > 0)
}

export default function ReviewMarquee() {
  const { data: liveReviews } = useQuery({
    queryKey: ['public-reviews-marquee'],
    queryFn: async () => {
      const res = await customerApi.getPublicReviews(20)
      return res.data as Review[]
    },
    staleTime: 5 * 60 * 1000,
  })

  const converted = liveReviews ? toMarqueeReviews(liveReviews) : []
  const reviews: MarqueeReview[] = converted.length >= MIN_LIVE_REVIEWS ? converted : FALLBACK_REVIEWS

  // Duplicate 4x for seamless loop
  const duplicated = [...reviews, ...reviews, ...reviews, ...reviews]

  return (
    <div className="w-full overflow-hidden bg-midnight-deep/50 py-6 border-y border-midnight-purple/20 backdrop-blur-sm">
      <div className="flex w-max animate-marquee">
        {duplicated.map((review, i) => (
          <div key={i} className="flex-shrink-0 w-80 mx-4 bg-wow-card border border-midnight-purple/30 rounded-xl p-4 shadow-lg">
            <div className="flex text-wow-gold mb-2">
              {[...Array(5)].map((_, j) => (
                <Star key={j} size={14} fill={j < review.rating ? 'currentColor' : 'none'} />
              ))}
            </div>
            <p className="text-midnight-silver/90 text-sm italic mb-3">"{review.text}"</p>
            <p className="text-wow-gold/80 text-xs font-bold">- {review.author}</p>
          </div>
        ))}
      </div>
    </div>
  )
}
