import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { categoryName, operationsApi, WORK_CATEGORIES } from '../../../services/api'
import { QUERY_KEYS } from '../../../constants/queryKeys'
import RecommendedBoosters from '../../../components/admin/RecommendedBoosters'
import BlockTitle from '../../../components/ui/BlockTitle'
import { FailedQuery } from '../../../components/ui/QueryError'

/** What a booster can say that they boost, with the word of their profile. */
const KINDS = WORK_CATEGORIES.map((category) => category.toLowerCase())

/** How the list of Assign Booster is made, with the points of the API, and who would be first in it for each kind of order. */
export default function BoosterRanking() {
  const [category, setCategory] = useState(KINDS[0])
  const query = useQuery({
    queryKey: QUERY_KEYS.boosterRanking(category),
    queryFn: () => operationsApi.getBoosterRanking(category),
    placeholderData: (before) => before,  // the page does not jump while another kind loads
  })
  const ranking = query.data?.data

  return (
    <section aria-labelledby="booster-ranking" className="card p-4 sm:p-6">
      <BlockTitle id="booster-ranking">Booster Recommendation Algorithm</BlockTitle>
      <p className="text-sm text-gray-400 mb-4">
        Assign Booster lists the boosters who are available, and each one gets points for what is known of them.
      </p>
      {query.isLoadingError ? <FailedQuery query={query} what="how the boosters are ranked" /> : !ranking ? (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3" aria-hidden="true">
          {[...Array(4)].map((_, i) => <div key={i} className="h-16 bg-wow-accent/40 rounded-lg animate-pulse" />)}
        </div>
      ) : (
        <>
          <dl className="grid grid-cols-1 md:grid-cols-2 gap-3 mb-4 text-sm">
            {ranking.factors.map(({ key, name, points, about }) => (
              <div key={key} className="bg-midnight-deep rounded-lg p-3">
                <dt className="flex justify-between gap-3 font-medium">{name} <span className="text-wow-gold">{points} points</span></dt>
                <dd className="text-xs text-gray-400 mt-1">{about}</dd>
              </div>
            ))}
          </dl>
          <p className="text-sm text-gray-400 mb-6">
            The best possible is {ranking.factors.reduce((sum, { points }) => sum + points, 0)}. {ranking.about_unknown} Whoever has less
            than {ranking.min_rating.toFixed(1)} stars, or {ranking.max_orders} orders already, is at the end and is not recommended.
          </p>
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-3">
            <h3 className="text-sm font-bold text-gray-400">Who would be first now</h3>
            <select value={category} onChange={(e) => setCategory(e.target.value)} aria-label="Kind of order" className="select text-sm w-full sm:w-48">
              {KINDS.map((kind) => <option key={kind} value={kind}>{categoryName(kind)}</option>)}
            </select>
          </div>
          <RecommendedBoosters boosters={ranking.recommendations} />
        </>
      )}
    </section>
  )
}
