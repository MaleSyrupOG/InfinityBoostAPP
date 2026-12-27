import { useQuery } from '@tanstack/react-query'
import { marketingApi } from '../services/api'
import BundleCard from '../components/BundleCard'
import { SEO } from '../components/SEO'
import InfinityLoader from '../components/InfinityLoader'
import RegionSelector from '../components/RegionSelector'
import { useRegion } from '../hooks/useRegion'

function Bundles() {
  const [region, setRegion] = useRegion()
  const { data, isLoading } = useQuery({
    queryKey: ['bundles', region],
    queryFn: () => marketingApi.getBundles(region),
  })

  const bundles = data?.data?.bundles || []

  return (
    <>
      <SEO
        title="WoW Bundle Deals | Discounted Boost Packages for Gold"
        description="Save up to 25% with our exclusive World of Warcraft bundle packages. Combine Mythic+, raids, and PvP boosts at discounted rates - all paid with in-game gold."
        keywords="WoW bundles, boost packages, discounted WoW boost, M+ bundle, raid bundle, PvP package, WoW gold deals, bundle discount, best WoW deals, The War Within bundles"
      />
      <div className="py-8 sm:py-12">
        <div className="container mx-auto px-4">
          {/* Header */}
        <div className="text-center mb-8 sm:mb-12">
          <h1 className="text-3xl sm:text-4xl font-bold mb-3 sm:mb-4">
            Bundle Deals
          </h1>
          <p className="text-gray-400 max-w-2xl mx-auto">
            Save big with our exclusive bundle packages! Get multiple services at a discounted rate.
          </p>
        </div>

        <div className="flex items-center justify-center gap-2 mb-6 sm:mb-8">
          <span className="text-sm sm:text-base text-gray-400">Region:</span>
          <RegionSelector value={region} onChange={setRegion} size="sm" />
        </div>

        {isLoading ? (
          <div className="text-center py-12 flex flex-col items-center gap-4">
            <InfinityLoader size="lg" color="gold" />
            <p className="text-gray-400">Loading bundles...</p>
          </div>
        ) : bundles.length === 0 ? (
          <div className="text-center py-12">
            <div className="text-6xl mb-4">📦</div>
            <h2 className="text-xl font-bold mb-2">No Bundles Available</h2>
            <p className="text-gray-400">
              Check back soon for exclusive bundle deals!
            </p>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
            {bundles.map((bundle) => (
              <BundleCard key={bundle.id} bundle={bundle} region={region} />
            ))}
          </div>
        )}

        {/* Info section */}
        <div className="mt-12 grid grid-cols-1 md:grid-cols-3 gap-6">
          <div className="card p-6 text-center">
            <div className="text-3xl mb-3">💰</div>
            <h3 className="font-bold mb-2">Save More</h3>
            <p className="text-gray-400 text-sm">
              Bundles offer up to 25% savings compared to purchasing services individually.
            </p>
          </div>
          <div className="card p-6 text-center">
            <div className="text-3xl mb-3">⚡</div>
            <h3 className="font-bold mb-2">Quick Setup</h3>
            <p className="text-gray-400 text-sm">
              Pre-configured options mean faster ordering and quicker service completion.
            </p>
          </div>
          <div className="card p-6 text-center">
            <div className="text-3xl mb-3">🎁</div>
            <h3 className="font-bold mb-2">Best Value</h3>
            <p className="text-gray-400 text-sm">
              Curated combinations of our most popular services at unbeatable prices.
            </p>
          </div>
        </div>
        </div>
      </div>
    </>
  )
}

export default Bundles
