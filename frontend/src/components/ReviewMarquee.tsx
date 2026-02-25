import { Star } from 'lucide-react'

const REVIEWS = [
  { text: "insane run, done in like 20 mins. booster was super chill", author: "Korgosh - Tarren Mill" },
  { text: "Needed 1800 for the xmog, they got it done fast without any issues. thanks!", author: "Valerius - Area 52" },
  { text: "very legit, paid gold and got my aotc in no time ty", author: "Zarok - Draenor" },
  { text: "fast response, got invite quickly. smooth +10 run overall", author: "Melantha - Kazzak" },
  { text: "good service, bought leveling for my alt and woke up to a 80 char ready for heroics. recommended", author: "Rynok - Twisting Nether" },
]

export default function ReviewMarquee() {
  // Double the reviews to create a seamless loop
  const duplicatedReviews = [...REVIEWS, ...REVIEWS, ...REVIEWS, ...REVIEWS]

  return (
    <div className="w-full overflow-hidden bg-midnight-deep/50 py-6 border-y border-midnight-purple/20 backdrop-blur-sm">
      <div className="flex w-max animate-marquee">
        {duplicatedReviews.map((review, i) => (
          <div key={i} className="flex-shrink-0 w-80 mx-4 bg-wow-card border border-midnight-purple/30 rounded-xl p-4 shadow-lg">
            <div className="flex text-wow-gold mb-2">
              {[...Array(5)].map((_, j) => <Star key={j} size={14} fill="currentColor" />)}
            </div>
            <p className="text-midnight-silver/90 text-sm italic mb-3">"{review.text}"</p>
            <p className="text-wow-gold/80 text-xs font-bold">- {review.author}</p>
          </div>
        ))}
      </div>
    </div>
  )
}
