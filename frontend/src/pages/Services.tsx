import { useState } from 'react'
import { useQuery, useMutation } from '@tanstack/react-query'
import { servicesApi, marketingApi, ordersApi, Service, Bundle } from '../services/api'
import { useAuth } from '../context/AuthContext'
import OrderModal from '../components/OrderModal'
import BundleCard from '../components/BundleCard'
import { SEO } from '../components/SEO'
import { useNavigate } from 'react-router'

// Available games - image path relative to public folder
// To use a local image: save it to frontend/public/ and use path like '/yourimage.jpg'
const games = [
  {
    id: 'wow-tww',
    name: 'World of Warcraft',
    expansion: 'The War Within',
    image: '/WoW_The_War_Within_Clash_Alleria_Wallpaper_Logo_1080x1920.png',
    available: true,
  },
  {
    id: 'wow-midnight',
    name: 'World of Warcraft',
    expansion: 'Midnight',
    image: 'https://i.redd.it/946pcwwaf1df1.png',
    available: true,
  },
]

const categories = [
  { id: 'all', name: 'All Services', icon: '🎮' },
  { id: 'bundles', name: 'Bundles', icon: '📦' },
  { id: 'MYTHIC_PLUS', name: 'Mythic+', icon: '🔑' },
  { id: 'RAID', name: 'Raids', icon: '⚔️' },
  { id: 'PVP', name: 'PvP', icon: '🏆' },
  { id: 'LEVELING', name: 'Leveling', icon: '📈' },
  { id: 'ACHIEVEMENT', name: 'Achievements', icon: '🎖️' },
  { id: 'custom_order', name: 'Custom Order', icon: '✨' },
]

// Sample services for demo (would come from API)
const sampleServices: Service[] = [
  {
    id: '1',
    name: 'Mythic+ 10 Key',
    category: 'MYTHIC_PLUS',
    description: 'Complete any +10 key with timer. Guaranteed completion.',
    price_eu: 150000,
    price_us: 120000,
    price_kr: 100000,
    price_tw: 100000,
    is_active: true,
    image_url: null,
    sort_order: 1,
    default_boosters_required: 1,
    created_at: '',
    options: [],
  },
  {
    id: '2',
    name: 'Mythic+ 15 Key',
    category: 'MYTHIC_PLUS',
    description: 'Complete any +15 key with timer. Great Vault upgrade.',
    price_eu: 300000,
    price_us: 250000,
    price_kr: 200000,
    price_tw: 200000,
    is_active: true,
    image_url: null,
    sort_order: 2,
    default_boosters_required: 1,
    created_at: '',
    options: [],
  },
  {
    id: '3',
    name: 'Mythic+ 20 Key',
    category: 'MYTHIC_PLUS',
    description: 'Complete any +20 key. Maximum Great Vault rewards.',
    price_eu: 500000,
    price_us: 400000,
    price_kr: 350000,
    price_tw: 350000,
    is_active: true,
    image_url: null,
    sort_order: 3,
    default_boosters_required: 1,
    created_at: '',
    options: [],
  },
  {
    id: '4',
    name: 'Heroic Raid Full Clear',
    category: 'RAID',
    description: 'Full heroic raid clear. All bosses, personal loot.',
    price_eu: 800000,
    price_us: 700000,
    price_kr: 600000,
    price_tw: 600000,
    is_active: true,
    image_url: null,
    sort_order: 1,
    default_boosters_required: 1,
    created_at: '',
    options: [],
  },
  {
    id: '5',
    name: 'Normal Raid Full Clear',
    category: 'RAID',
    description: 'Full normal raid clear. All bosses, personal loot.',
    price_eu: 200000,
    price_us: 180000,
    price_kr: 150000,
    price_tw: 150000,
    is_active: true,
    image_url: null,
    sort_order: 2,
    default_boosters_required: 1,
    created_at: '',
    options: [],
  },
  {
    id: '6',
    name: '2100 PvP Rating',
    category: 'PVP',
    description: 'Reach 2100 rating in any bracket. Elite gear unlocked.',
    price_eu: 1200000,
    price_us: 1000000,
    price_kr: 900000,
    price_tw: 900000,
    is_active: true,
    image_url: null,
    sort_order: 1,
    default_boosters_required: 1,
    created_at: '',
    options: [],
  },
  {
    id: '7',
    name: '1800 PvP Rating',
    category: 'PVP',
    description: 'Reach 1800 rating in any bracket. Upgrade your gear.',
    price_eu: 500000,
    price_us: 400000,
    price_kr: 350000,
    price_tw: 350000,
    is_active: true,
    image_url: null,
    sort_order: 2,
    default_boosters_required: 1,
    created_at: '',
    options: [],
  },
  {
    id: '8',
    name: '1-70 Leveling',
    category: 'LEVELING',
    description: 'Level your character from 1 to 70. Quick and efficient.',
    price_eu: 300000,
    price_us: 250000,
    price_kr: 200000,
    price_tw: 200000,
    is_active: true,
    image_url: null,
    sort_order: 1,
    default_boosters_required: 1,
    created_at: '',
    options: [],
  },
]

function Services() {
  const [selectedGame, setSelectedGame] = useState<string | null>(null)
  const [selectedCategory, setSelectedCategory] = useState('all')
  const [selectedRegion, setSelectedRegion] = useState<'eu' | 'us'>('eu')
  const [selectedService, setSelectedService] = useState<Service | null>(null)
  const [isOrderModalOpen, setIsOrderModalOpen] = useState(false)
  const { isAuthenticated } = useAuth()
  const navigate = useNavigate()

  // Custom order form state
  const [customOrderForm, setCustomOrderForm] = useState({
    title: '',
    description: '',
    category: 'MYTHIC_PLUS',
    characterName: '',
    realm: '',
    faction: 'alliance' as 'alliance' | 'horde',
    budget: '',
  })
  const [customOrderSubmitting, setCustomOrderSubmitting] = useState(false)
  const [customOrderSuccess, setCustomOrderSuccess] = useState(false)

  const createCustomOrder = useMutation({
    mutationFn: (data: {
      service_id: null
      character_name: string
      character_realm: string
      faction: 'alliance' | 'horde'
      region: 'eu' | 'us' | 'kr' | 'tw'
      notes: string
    }) => ordersApi.create(data),
    onSuccess: () => {
      setCustomOrderSuccess(true)
      setCustomOrderForm({
        title: '',
        description: '',
        category: 'MYTHIC_PLUS',
        characterName: '',
        realm: '',
        faction: 'alliance',
        budget: '',
      })
      setTimeout(() => {
        setCustomOrderSuccess(false)
        navigate('/dashboard')
      }, 2000)
    },
    onSettled: () => {
      setCustomOrderSubmitting(false)
    },
  })

  const handleCustomOrderSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    if (!isAuthenticated) return

    setCustomOrderSubmitting(true)
    const notes = `
🎯 CUSTOM ORDER REQUEST
━━━━━━━━━━━━━━━━━━━━━━━

📋 Title: ${customOrderForm.title}
📁 Category: ${customOrderForm.category}
💰 Budget: ${customOrderForm.budget || 'Not specified'}

📝 Request Details:
${customOrderForm.description}
    `.trim()

    createCustomOrder.mutate({
      service_id: null,
      character_name: customOrderForm.characterName || 'Not provided',
      character_realm: customOrderForm.realm || 'Not provided',
      faction: customOrderForm.faction,
      region: selectedRegion,
      notes,
    })
  }

  const { data: apiServices, isLoading } = useQuery({
    queryKey: ['services', selectedCategory],
    queryFn: () =>
      servicesApi.list(selectedCategory !== 'all' && selectedCategory !== 'bundles' && selectedCategory !== 'custom_order' ? selectedCategory : undefined),
    enabled: selectedCategory !== 'bundles' && selectedCategory !== 'custom_order' && selectedGame !== null,
    staleTime: 0,
    gcTime: 0,
    refetchOnMount: 'always',
    refetchOnWindowFocus: true,
  })

  const { data: bundlesData, isLoading: bundlesLoading } = useQuery({
    queryKey: ['bundles'],
    queryFn: () => marketingApi.getBundles(),
    enabled: (selectedCategory === 'bundles' || selectedCategory === 'all') && selectedGame !== null,
    staleTime: 0,
    gcTime: 0,
    refetchOnMount: 'always',
    refetchOnWindowFocus: true,
  })

  // Use API services if available, only fall back to sample services if API returned empty (not while loading)
  const services: Service[] = isLoading ? [] : (apiServices?.data?.length ? apiServices.data : sampleServices)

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

  const handleGameSelect = (gameId: string) => {
    const game = games.find(g => g.id === gameId)
    if (game?.available) {
      setSelectedGame(gameId)
    }
  }

  const handleBackToGames = () => {
    setSelectedGame(null)
    setSelectedCategory('all')
  }

  // Game Selection View
  if (!selectedGame) {
    return (
      <div className="py-8 sm:py-12">
        <div className="container mx-auto px-4">
          <div className="text-center mb-8 sm:mb-12">
            <h1 className="text-2xl sm:text-4xl font-bold mb-3 sm:mb-4">Select Your Game</h1>
            <p className="text-sm sm:text-base text-gray-400 max-w-2xl mx-auto">
              Choose your game to browse our boosting services
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-6 max-w-3xl mx-auto justify-center">
            {games.map((game, index) => (
              <div
                key={game.id}
                onClick={() => handleGameSelect(game.id)}
                className={`group relative rounded-xl h-64 sm:h-80 overflow-hidden transition-all duration-300 bg-black ${
                  game.available
                    ? 'cursor-pointer hover:scale-105 hover:shadow-2xl hover:shadow-wow-gold/20 hover:ring-2 hover:ring-wow-gold'
                    : 'cursor-not-allowed'
                }`}
              >
                {/* Background image using inline style for reliability */}
                <div
                  className={`absolute inset-0 ${!game.available ? 'grayscale' : ''}`}
                  style={{
                    backgroundImage: `url("${game.image}")`,
                    backgroundSize: 'cover',
                    backgroundPosition: 'center',
                  }}
                />

                {/* Dark gradient overlay for text readability */}
                <div
                  className="absolute inset-0"
                  style={{
                    background: game.available
                      ? 'linear-gradient(to top, rgba(0,0,0,0.85) 0%, rgba(0,0,0,0.3) 50%, transparent 100%)'
                      : 'linear-gradient(to top, rgba(0,0,0,0.9) 0%, rgba(0,0,0,0.5) 50%, rgba(0,0,0,0.3) 100%)'
                  }}
                />

                {/* POPULAR badge on first game */}
                {index === 0 && game.available && (
                  <div className="absolute top-3 right-3 z-20 bg-wow-gold text-black text-xs font-bold px-2.5 py-1 rounded-full shadow-lg">
                    POPULAR
                  </div>
                )}

                {/* Coming Soon overlay for disabled games */}
                {!game.available && (
                  <div className="absolute inset-0 z-10 flex items-center justify-center">
                    <div className="bg-black/60 backdrop-blur-sm border border-white/10 rounded-lg px-4 py-2">
                      <span className="text-white/70 font-semibold text-sm">Coming Soon</span>
                    </div>
                  </div>
                )}

                {/* Content */}
                <div className="relative z-10 h-full flex flex-col justify-end p-6">
                  <h2 className="text-xl sm:text-2xl font-bold text-white mb-1">
                    {game.name}
                  </h2>
                  <p className="text-wow-gold text-lg sm:text-xl font-semibold">
                    {game.expansion}
                  </p>

                  {game.available && (
                    <span className="mt-3 inline-block bg-wow-gold/20 border border-wow-gold text-white text-xs sm:text-sm px-3 py-1 rounded-full w-fit font-semibold group-hover:bg-wow-gold/40 transition-colors shimmer-on-hover">
                      Browse Services
                    </span>
                  )}
                </div>
              </div>
            ))}
          </div>

          {/* More games coming soon */}
          <div className="text-center mt-8">
            <p className="text-midnight-silver/50 text-sm">
              More games coming soon. Stay tuned on our{' '}
              <a
                href="https://discord.gg/sNNhdhGRXB"
                target="_blank"
                rel="noopener noreferrer"
                className="text-midnight-ethereal hover:text-wow-gold transition-colors"
              >
                Discord
              </a>{' '}
              for announcements.
            </p>
          </div>
        </div>
      </div>
    )
  }

  // Services View
  const currentGame = games.find(g => g.id === selectedGame)

  return (
    <>
      <SEO
        title="WoW Boosting Services | Mythic+, Raids, PvP Boost for Gold"
        description="Browse our complete catalog of World of Warcraft boosting services. Mythic+ dungeon carries, raid boosts, PvP rating services, leveling, and achievements - all paid with in-game gold."
        keywords="WoW services, Mythic+ boost, raid carry, PvP boost, leveling service, achievement boost, WoW gold boost, buy boost with gold, M+ carry, The War Within services, TWW boost"
      />
      <div className="py-8 sm:py-12">
        <div className="container mx-auto px-4">
          {/* Header with Back Button */}
        <div className="mb-6">
          <button
            onClick={handleBackToGames}
            className="flex items-center gap-2 text-gray-400 hover:text-wow-gold transition-colors mb-4"
          >
            <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 19l-7-7 7-7" />
            </svg>
            Back to Games
          </button>

          <div className="text-center">
            <div className="inline-flex items-center gap-2 bg-wow-accent/50 rounded-full px-4 py-1 mb-3">
              <span className="text-wow-gold font-semibold">{currentGame?.name}</span>
              <span className="text-gray-400">|</span>
              <span className="text-white">{currentGame?.expansion}</span>
            </div>
            <h1 className="text-2xl sm:text-4xl font-bold mb-3 sm:mb-4">Our Services</h1>
            <p className="text-sm sm:text-base text-gray-400 max-w-2xl mx-auto">
              Browse our complete catalog of boosting services. All prices are in WoW gold.
            </p>
          </div>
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

        {/* Custom Order Section */}
        {selectedCategory === 'custom_order' && (
          <div className="max-w-4xl mx-auto">
            {/* Hero Section */}
            <div className="text-center mb-8">
              <div className="inline-flex items-center justify-center w-20 h-20 rounded-full bg-gradient-to-br from-wow-gold/20 to-purple-600/20 border border-wow-gold/30 mb-4">
                <span className="text-4xl">✨</span>
              </div>
              <h2 className="text-2xl sm:text-3xl font-bold mb-3">
                Create Your <span className="text-wow-gold">Custom Order</span>
              </h2>
              <p className="text-gray-400 max-w-xl mx-auto">
                Can't find what you're looking for? Describe your needs and our team will create a personalized offer just for you!
              </p>
            </div>

            {/* Features */}
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 mb-8">
              <div className="bg-wow-card/50 border border-wow-accent/30 rounded-xl p-4 text-center">
                <div className="text-2xl mb-2">💬</div>
                <h3 className="font-semibold text-white mb-1">Personalized Quote</h3>
                <p className="text-xs text-gray-400">Get a custom price based on your specific needs</p>
              </div>
              <div className="bg-wow-card/50 border border-wow-accent/30 rounded-xl p-4 text-center">
                <div className="text-2xl mb-2">⚡</div>
                <h3 className="font-semibold text-white mb-1">Fast Response</h3>
                <p className="text-xs text-gray-400">Our team responds within minutes</p>
              </div>
              <div className="bg-wow-card/50 border border-wow-accent/30 rounded-xl p-4 text-center">
                <div className="text-2xl mb-2">🛡️</div>
                <h3 className="font-semibold text-white mb-1">Safe & Secure</h3>
                <p className="text-xs text-gray-400">Same guarantees as all our services</p>
              </div>
            </div>

            {/* Form */}
            {!isAuthenticated ? (
              <div className="bg-gradient-to-br from-wow-card to-wow-accent/20 border border-wow-gold/20 rounded-2xl p-8 text-center">
                <div className="text-5xl mb-4">🔐</div>
                <h3 className="text-xl font-bold mb-2">Login Required</h3>
                <p className="text-gray-400 mb-4">Please login to create a custom order</p>
                <button
                  onClick={() => navigate('/login')}
                  className="btn-primary px-8 py-3"
                >
                  Login to Continue
                </button>
              </div>
            ) : customOrderSuccess ? (
              <div className="bg-gradient-to-br from-green-900/30 to-wow-card border border-green-500/30 rounded-2xl p-8 text-center">
                <div className="text-5xl mb-4">🎉</div>
                <h3 className="text-xl font-bold text-green-400 mb-2">Order Submitted!</h3>
                <p className="text-gray-400">Redirecting you to your dashboard...</p>
              </div>
            ) : (
              <form onSubmit={handleCustomOrderSubmit} className="bg-gradient-to-br from-wow-card to-wow-accent/10 border border-wow-accent/30 rounded-2xl p-6 sm:p-8">
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-6 mb-6">
                  {/* Order Title */}
                  <div className="sm:col-span-2">
                    <label className="block text-sm font-medium text-gray-300 mb-2">
                      What do you need? *
                    </label>
                    <input
                      type="text"
                      value={customOrderForm.title}
                      onChange={(e) => setCustomOrderForm({ ...customOrderForm, title: e.target.value })}
                      placeholder="e.g., Mythic +20 weekly run, Specific achievement..."
                      className="input w-full"
                      required
                    />
                  </div>

                  {/* Category */}
                  <div>
                    <label className="block text-sm font-medium text-gray-300 mb-2">
                      Category
                    </label>
                    <select
                      value={customOrderForm.category}
                      onChange={(e) => setCustomOrderForm({ ...customOrderForm, category: e.target.value })}
                      className="select w-full"
                    >
                      <option value="MYTHIC_PLUS">Mythic+</option>
                      <option value="RAID">Raids</option>
                      <option value="PVP">PvP</option>
                      <option value="LEVELING">Leveling</option>
                      <option value="ACHIEVEMENT">Achievements</option>
                      <option value="OTHER">Other</option>
                    </select>
                  </div>

                  {/* Budget */}
                  <div>
                    <label className="block text-sm font-medium text-gray-300 mb-2">
                      Your Budget (Gold)
                    </label>
                    <input
                      type="text"
                      value={customOrderForm.budget}
                      onChange={(e) => setCustomOrderForm({ ...customOrderForm, budget: e.target.value })}
                      placeholder="e.g., 500K, 1M, Flexible..."
                      className="input w-full"
                    />
                  </div>

                  {/* Character Name */}
                  <div>
                    <label className="block text-sm font-medium text-gray-300 mb-2">
                      Character Name
                    </label>
                    <input
                      type="text"
                      value={customOrderForm.characterName}
                      onChange={(e) => setCustomOrderForm({ ...customOrderForm, characterName: e.target.value })}
                      placeholder="Your character name"
                      className="input w-full"
                    />
                  </div>

                  {/* Realm */}
                  <div>
                    <label className="block text-sm font-medium text-gray-300 mb-2">
                      Realm
                    </label>
                    <input
                      type="text"
                      value={customOrderForm.realm}
                      onChange={(e) => setCustomOrderForm({ ...customOrderForm, realm: e.target.value })}
                      placeholder="Your realm"
                      className="input w-full"
                    />
                  </div>

                  {/* Faction */}
                  <div className="sm:col-span-2">
                    <label className="block text-sm font-medium text-gray-300 mb-2">
                      Faction
                    </label>
                    <div className="flex gap-4">
                      <button
                        type="button"
                        onClick={() => setCustomOrderForm({ ...customOrderForm, faction: 'alliance' })}
                        className={`flex-1 py-3 px-4 rounded-xl font-medium transition-all duration-200 flex items-center justify-center gap-2 ${
                          customOrderForm.faction === 'alliance'
                            ? 'bg-wow-alliance text-white ring-2 ring-wow-alliance ring-offset-2 ring-offset-wow-card'
                            : 'bg-wow-accent/50 text-gray-300 hover:bg-wow-accent'
                        }`}
                      >
                        <span className="text-xl">🦁</span>
                        Alliance
                      </button>
                      <button
                        type="button"
                        onClick={() => setCustomOrderForm({ ...customOrderForm, faction: 'horde' })}
                        className={`flex-1 py-3 px-4 rounded-xl font-medium transition-all duration-200 flex items-center justify-center gap-2 ${
                          customOrderForm.faction === 'horde'
                            ? 'bg-wow-horde text-white ring-2 ring-wow-horde ring-offset-2 ring-offset-wow-card'
                            : 'bg-wow-accent/50 text-gray-300 hover:bg-wow-accent'
                        }`}
                      >
                        <span className="text-xl">🐺</span>
                        Horde
                      </button>
                    </div>
                  </div>

                  {/* Description */}
                  <div className="sm:col-span-2">
                    <label className="block text-sm font-medium text-gray-300 mb-2">
                      Describe your request in detail *
                    </label>
                    <textarea
                      value={customOrderForm.description}
                      onChange={(e) => setCustomOrderForm({ ...customOrderForm, description: e.target.value })}
                      placeholder="Tell us exactly what you need. Include any specific requirements, timing preferences, or questions you have..."
                      className="input w-full min-h-[120px] resize-y"
                      required
                    />
                  </div>
                </div>

                {/* Region Selection */}
                <div className="flex items-center justify-between mb-6 p-4 bg-black/20 rounded-xl">
                  <div>
                    <span className="text-sm text-gray-400">Selected Region:</span>
                    <span className="ml-2 font-semibold text-white">{selectedRegion.toUpperCase()}</span>
                  </div>
                  <div className="flex gap-2">
                    <button
                      type="button"
                      onClick={() => setSelectedRegion('eu')}
                      className={`px-4 py-2 rounded-lg text-sm font-medium transition-colors ${
                        selectedRegion === 'eu'
                          ? 'bg-wow-gold text-black'
                          : 'bg-wow-accent/50 text-gray-300 hover:bg-wow-accent'
                      }`}
                    >
                      EU
                    </button>
                    <button
                      type="button"
                      onClick={() => setSelectedRegion('us')}
                      className={`px-4 py-2 rounded-lg text-sm font-medium transition-colors ${
                        selectedRegion === 'us'
                          ? 'bg-wow-gold text-black'
                          : 'bg-wow-accent/50 text-gray-300 hover:bg-wow-accent'
                      }`}
                    >
                      US
                    </button>
                  </div>
                </div>

                {/* Submit Button */}
                <button
                  type="submit"
                  disabled={customOrderSubmitting || !customOrderForm.title || !customOrderForm.description}
                  className="w-full py-4 rounded-xl font-bold text-lg transition-all duration-300 bg-gradient-to-r from-wow-gold to-yellow-500 text-black hover:from-yellow-400 hover:to-wow-gold disabled:opacity-50 disabled:cursor-not-allowed shadow-lg hover:shadow-wow-gold/25"
                >
                  {customOrderSubmitting ? (
                    <span className="flex items-center justify-center gap-2">
                      <svg className="animate-spin h-5 w-5" viewBox="0 0 24 24">
                        <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" fill="none" />
                        <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z" />
                      </svg>
                      Submitting...
                    </span>
                  ) : (
                    <span className="flex items-center justify-center gap-2">
                      <span>✨</span>
                      Submit Custom Order
                    </span>
                  )}
                </button>

                <p className="text-center text-xs text-gray-500 mt-4">
                  Our team will review your request and contact you with a quote via Discord or email.
                </p>
              </form>
            )}
          </div>
        )}

        {/* Services Grid (not shown when only bundles or custom_order is selected) */}
        {selectedCategory !== 'bundles' && selectedCategory !== 'custom_order' && (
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
                  className="card service-card-glow border border-midnight-purple/20 transition-all duration-300 hover:-translate-y-1.5 hover:shadow-lg hover:shadow-wow-gold/10 hover:border-wow-gold/40 p-4 sm:p-6"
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

        {!isLoading && selectedCategory !== 'bundles' && selectedCategory !== 'custom_order' && filteredServices.length === 0 && (
          <div className="text-center py-12 text-gray-400">
            No services found in this category.
          </div>
        )}

        {!apiServices?.data?.length && !isLoading && selectedCategory !== 'bundles' && selectedCategory !== 'custom_order' && (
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
    </>
  )
}

export default Services
