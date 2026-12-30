import type { BoosterPlace, BoosterPlaces } from '../../services/api'
import { formatCount, ordinal } from '../../utils/format'

/** The place of a booster in each figure. Whoever has none (nobody reviewed them, or ever asked them) has no place: they are not the last. */
function RankingCard({ places }: { places: BoosterPlaces }) {
  const rows: [string, BoosterPlace | null][] = [
    ['Completed Orders', places.completions],
    ['Average Rating', places.rating],
    ['Response Time', places.response_time],
    ['Acceptance Rate', places.acceptance_rate],
  ]
  return (
    <section aria-label="Your Rankings" className="bg-wow-accent rounded-lg p-5">
      <h3 className="text-sm font-bold text-white uppercase tracking-wide">Your Rankings</h3>
      <p className="text-xs text-gray-400 mt-1 mb-4">Among the boosters who have completed an order</p>
      <ul className="space-y-3 text-sm">
        {rows.map(([name, at]) => (
          <li key={name} className="flex items-center justify-between gap-3">
            <span className="text-gray-400">{name}</span>
            {at ? <span className="font-semibold text-white">{ordinal(at.place)} of {formatCount(at.of)}</span> : <span className="text-gray-500">N/A</span>}
          </li>
        ))}
      </ul>
    </section>
  )
}

export default RankingCard
