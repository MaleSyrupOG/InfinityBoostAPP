import { Star } from 'lucide-react'

const REVIEWS = [
  { text: "Insane run. The booster carried my fresh alt through a +10 without a single wipe. Highly recommend.", author: "FrostyMage - Tarren Mill" },
  { text: "Got my 2k rating in 2s faster than expected. Solid communication and zero toxicity.", author: "HolyPala - Area 52" },
  { text: "Bought AOTC because my guild disbanded. Super clean run, even got funneled a tier piece!", author: "ZugZug - Draenor" },
  { text: "Traded the gold on Illidan, invite came 2 mins later. Safe and legit service.", author: "Stealthy - Kazzak" },
  { text: "Used them for my 70-80 leveling. Went to sleep and woke up to a max level character ready for heroics.", author: "DkSmash - Twisting Nether" },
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
