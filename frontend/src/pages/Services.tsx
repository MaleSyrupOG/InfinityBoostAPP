import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { servicesApi, marketingApi, Service, Bundle } from '../services/api'
import { useAuth } from '../context/AuthContext'
import OrderModal from '../components/OrderModal'
import BundleCard from '../components/BundleCard'

const categories = [
  { id: 'all', name: 'All Services', icon: '🎮' },
  { id: 'bundles', name: 'Bundles', icon: '📦' },
  { id: 'mythic_plus', name: 'Mythic+', icon: '🔑' },
  { id: 'raid', name: 'Raids', icon: '⚔️' },
  { id: 'pvp', name: 'PvP', icon: '🏆' },
  { id: 'leveling', name: 'Leveling', icon: '📈' },
  { id: 'achievement', name: 'Achievements', icon: '🎖️' },
  { id: 'gift_card', name: 'Gift Cards', icon: '🎁' },
]

// Sample services for demo (would come from API)
const sampleServices: Service[] = [
  {
    id: '1',
    name: 'Mythic+ 10 Key',
    category: 'mythic_plus',
    description: 'Complete any +10 key with timer. Guaranteed completion.',
    price_eu: 150000,
    price_us: 120000,
    price_kr: 100000,
    price_tw: 100000,
    is_active: true,
    image_url: null,
    sort_order: 1,
    created_at: '',
    options: [],
  },
  {
    id: '2',
    name: 'Mythic+ 15 Key',
    category: 'mythic_plus',
    description: 'Complete any +15 key with timer. Great Vault upgrade.',
    price_eu: 300000,
    price_us: 250000,
    price_kr: 200000,
    price_tw: 200000,
    is_active: true,
    image_url: null,
    sort_order: 2,
    created_at: '',
    options: [],
  },
  {
    id: '3',
    name: 'Mythic+ 20 Key',
    category: 'mythic_plus',
    description: 'Complete any +20 key. Maximum Great Vault rewards.',
    price_eu: 500000,
    price_us: 400000,
    price_kr: 350000,
    price_tw: 350000,
    is_active: true,
    image_url: null,
    sort_order: 3,
    created_at: '',
    options: [],
  },
  {
    id: '4',
    name: 'Heroic Raid Full Clear',
    category: 'raid',
    description: 'Full heroic raid clear. All bosses, personal loot.',
    price_eu: 800000,
    price_us: 700000,
    price_kr: 600000,
    price_tw: 600000,
    is_active: true,
    image_url: null,
    sort_order: 1,
    created_at: '',
    options: [],
  },
  {
    id: '5',
    name: 'Normal Raid Full Clear',
    category: 'raid',
    description: 'Full normal raid clear. All bosses, personal loot.',
    price_eu: 200000,
    price_us: 180000,
    price_kr: 150000,
    price_tw: 150000,
    is_active: true,
    image_url: null,
    sort_order: 2,
    created_at: '',
    options: [],
  },
  {
    id: '6',
    name: '2100 PvP Rating',
    category: 'pvp',
    description: 'Reach 2100 rating in any bracket. Elite gear unlocked.',
    price_eu: 1200000,
    price_us: 1000000,
    price_kr: 900000,
    price_tw: 900000,
    is_active: true,
    image_url: null,
    sort_order: 1,
    created_at: '',
    options: [],
  },
  {
    id: '7',
    name: '1800 PvP Rating',
    category: 'pvp',
    description: 'Reach 1800 rating in any bracket. Upgrade your gear.',
    price_eu: 500000,
    price_us: 400000,
    price_kr: 350000,
    price_tw: 350000,
    is_active: true,
    image_url: null,
    sort_order: 2,
    created_at: '',
    options: [],
  },
  {
    id: '8',
    name: '1-70 Leveling',
    category: 'leveling',
    description: 'Level your character from 1 to 70. Quick and efficient.',
    price_eu: 300000,
    price_us: 250000,
    price_kr: 200000,
    price_tw: 200000,
    is_active: true,
    image_url: null,
    sort_order: 1,
    created_at: '',
    options: [],
  },
]

function Services() {
  const [selectedCategory, setSelectedCategory] = useState('all')
  const [selectedRegion, setSelectedRegion] = useState<'eu' | 'us'>('eu')
  const [selectedService, setSelectedService] = useState<Service | null>(null)
  const [isOrderModalOpen, setIsOrderModalOpen] = useState(false)
  const { isAuthenticated } = useAuth()

  const { data: apiServices, isLoading } = useQuery({
    queryKey: ['services', selectedCategory],
    queryFn: () =>
      servicesApi.list(selectedCategory !== 'all' && selectedCategory !== 'bundles' ? selectedCategory : undefined),
    enabled: selectedCategory !== 'bundles',
  })

  const { data: bundlesData, isLoading: bundlesLoading } = useQuery({
    queryKey: ['bundles'],
    queryFn: () => marketingApi.getBundles(),
    enabled: selectedCategory === 'bundles' || selectedCategory === 'all',
  })

  // Use API services if available, otherwise fall back to sample services
  const services: Service[] = apiServices?.data?.length ? apiServices.data : sampleServices

  const filteredServices =
    selectedCategory === 'all'
      ? services
      : services.filter((s) => s.category === selectedCategory)

  const formatGold = (amount: number) => {
    if (amount >= 1000000) {
      return `${(amount / 1000000).toFixed(1)}M`
    }
    return `${(amount / 1000).toFixed(0)}K`
  }

  const getPrice = (service: Service) => {
    return selectedRegion === 'eu' ? service.price_eu : service.price_us
  }

  const handleOrder = (service: Service) => {
    setSelectedService(service)
    setIsOrderModalOpen(true)
  }

  return (
    <div className="py-8 sm:py-12">
      <div className="container mx-auto px-4">
        <div className="text-center mb-8 sm:mb-12">
          <h1 className="text-2xl sm:text-4xl font-bold mb-3 sm:mb-4">Our Services</h1>
          <p className="text-sm sm:text-base text-gray-400 max-w-2xl mx-auto">
            Browse our complete catalog of boosting services. All prices are in WoW gold.
          </p>
        </div>

        {/* Filters */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 mb-6 sm:mb-8">
          {/* Category Tabs - scrollable on mobile */}
          <div className="overflow-x-auto -mx-4 px-4 sm:mx-0 sm:px-0">
            <div className="flex gap-2 min-w-max">
              {categories.map((cat) => (
                <button
                  key={cat.id}
                  onClick={() => setSelectedCategory(cat.id)}
                  className={`px-3 sm:px-4 py-2 rounded-lg transition-colors whitespace-nowrap text-sm sm:text-base ${
                    selectedCategory === cat.id
                      ? 'bg-wow-gold text-black'
                      : 'bg-wow-card hover:bg-wow-accent'
                  }`}
                >
                  <span className="mr-1 sm:mr-2">{cat.icon}</span>
                  {cat.name}
                </button>
              ))}
            </div>
          </div>

          {/* Region Selector */}
          <div className="flex items-center space-x-2">
            <span className="text-sm sm:text-base text-gray-400">Region:</span>
            <select
              value={selectedRegion}
              onChange={(e) => setSelectedRegion(e.target.value as 'eu' | 'us')}
              className="select w-24"
            >
              <option value="eu">EU</option>
              <option value="us">US</option>
            </select>
          </div>
        </div>

        {/* Bundles Section (when bundles category is selected or on "all") */}
        {(selectedCategory === 'bundles' || selectedCategory === 'all') && bundlesData?.data?.bundles && bundlesData.data.bundles.length > 0 && (
          <div className={selectedCategory === 'all' ? 'mb-8' : ''}>
            {selectedCategory === 'all' && (
              <h2 className="text-xl font-bold mb-4 flex items-center">
                <span className="mr-2">📦</span> Bundle Deals
                <span className="ml-2 text-sm text-wow-gold font-normal">Save more!</span>
              </h2>
            )}
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4 sm:gap-6">
              {bundlesData.data.bundles.map((bundle: Bundle) => (
                <BundleCard key={bundle.id} bundle={bundle} region={selectedRegion} />
              ))}
            </div>
          </div>
        )}

        {/* Services Grid (not shown when only bundles is selected) */}
        {selectedCategory !== 'bundles' && (
          <>
            {selectedCategory === 'all' && (bundlesData?.data?.bundles?.length ?? 0) > 0 && (
              <h2 className="text-xl font-bold mb-4 flex items-center">
                <span className="mr-2">🎮</span> Individual Services
              </h2>
            )}
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-4 sm:gap-6">
              {filteredServices.map((service) => (
                <div
                  key={service.id}
                  className="card hover:border-wow-gold border border-transparent transition-all sm:hover:transform sm:hover:scale-105 overflow-hidden p-4 sm:p-6"
                >
                  {/* Service Image */}
                  {service.image_url ? (
                    <div className="relative -mx-4 sm:-mx-6 -mt-4 sm:-mt-6 mb-4">
                      <img
                        src={`${import.meta.env.VITE_API_URL || 'http://localhost:8000'}${service.image_url}`}
                        alt={service.name}
                        className="w-full h-32 sm:h-40 object-cover"
                      />
                      <div className="absolute inset-0 bg-gradient-to-t from-wow-card to-transparent" />
                      <span className="absolute top-2 right-2 text-xs bg-wow-accent/90 px-2 py-1 rounded">
                        {categories.find((c) => c.id === service.category)?.name}
                      </span>
                    </div>
                  ) : (
                    <div className="flex items-center justify-between mb-3 sm:mb-4">
                      <span className="text-xl sm:text-2xl">
                        {categories.find((c) => c.id === service.category)?.icon || '🎮'}
                      </span>
                      <span className="text-xs bg-wow-accent px-2 py-1 rounded">
                        {categories.find((c) => c.id === service.category)?.name}
                      </span>
                    </div>
                  )}

                  <h3 className="text-base sm:text-lg font-bold mb-1 sm:mb-2">{service.name}</h3>
                  <p className="text-gray-400 text-xs sm:text-sm mb-3 sm:mb-4 line-clamp-2">{service.description}</p>

                  <div className="flex items-center justify-between">
                    <div>
                      <div className="text-wow-gold text-lg sm:text-xl font-bold">
                        {formatGold(getPrice(service))}g
                      </div>
                      <div className="text-xs text-gray-500">
                        {selectedRegion.toUpperCase()} Server
                      </div>
                    </div>
                    <button
                      onClick={() => handleOrder(service)}
                      className="btn-primary text-sm sm:text-base px-3 sm:px-4"
                      disabled={!isAuthenticated}
                    >
                      {isAuthenticated ? 'Order' : 'Login'}
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </>
        )}

        {(isLoading || bundlesLoading) && (
          <div className="text-center py-12 text-gray-400">
            Loading...
          </div>
        )}

        {!isLoading && !bundlesLoading && selectedCategory === 'bundles' && (!bundlesData?.data?.bundles || bundlesData.data.bundles.length === 0) && (
          <div className="text-center py-12 text-gray-400">
            No bundles available right now. Check back soon!
          </div>
        )}

        {!isLoading && selectedCategory !== 'bundles' && filteredServices.length === 0 && (
          <div className="text-center py-12 text-gray-400">
            No services found in this category.
          </div>
        )}

        {!apiServices?.data?.length && !isLoading && selectedCategory !== 'bundles' && (
          <div className="text-center mt-4 text-yellow-500 text-sm">
            Showing sample data. Add services via the API to see real data.
          </div>
        )}
      </div>

      {/* Order Modal */}
      {selectedService && (
        <OrderModal
          service={selectedService}
          region={selectedRegion}
          isOpen={isOrderModalOpen}
          onClose={() => {
            setIsOrderModalOpen(false)
            setSelectedService(null)
          }}
        />
      )}
    </div>
  )
}

export default Services
