import { Star } from 'lucide-react'

const REVIEWS = [
  { text: "Fastest boost ever. Booster was super chill. 10/10", author: "MagePlayer99" },
  { text: "Got my Mythic+ done in record time. highly recommend.", author: "HealerMain" },
  { text: "Incredible service, very professional and safe.", author: "TankGod" },
  { text: "Cheap, fast, and the support was very responsive.", author: "RogueOne" },
  { text: "Will definitely buy again for the next raid tier.", author: "HunterX" },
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
