import { useState, useEffect, useRef } from 'react'
import { useQuery, useMutation } from '@tanstack/react-query'
import { servicesApi, categoriesApi, marketingApi, ordersApi, gamesApi, Service, Category, Bundle, Game, FlashSale } from '../services/api'
import { useAuth } from '../context/AuthContext'
import OrderModal from '../components/OrderModal'
import BundleCard from '../components/BundleCard'
import ServiceCard from '../components/ServiceCard'
import { SEO } from '../components/SEO'
import InfinityLoader from '../components/InfinityLoader'
import { useNavigate, useSearchParams } from 'react-router'
import { ChevronRight, Search, X } from 'lucide-react'

const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000'

// UI-only tab definitions (not backed by API categories)
interface TabDef {
  id: string
  name: string
  icon: string
  service_count?: number
}

const STATIC_TABS_BEFORE: TabDef[] = [
  { id: 'all', name: 'All Services', icon: '\uD83C\uDFAE' },
  { id: 'bundles', name: 'Bundles', icon: '\uD83D\uDCE6' },
]
const STATIC_TABS_AFTER: TabDef[] = [
  { id: 'custom_order', name: 'Custom Order', icon: '\u2728' },
]


function Services() {
  const [searchParams, setSearchParams] = useSearchParams()
  const selectedGameId = searchParams.get('game') || null
  const selectedCategory = searchParams.get('category') || 'all'
  const rawRegion = searchParams.get('region')
  const selectedRegion: 'eu' | 'us' = rawRegion === 'us' ? 'us' : 'eu'
  const search = searchParams.get('search') || ''
  const rawPriceMin = searchParams.get('price_min') ? Number(searchParams.get('price_min')) : undefined
  const priceMin = rawPriceMin !== undefined && !Number.isNaN(rawPriceMin) ? rawPriceMin : undefined
  const rawPriceMax = searchParams.get('price_max') ? Number(searchParams.get('price_max')) : undefined
  const priceMax = rawPriceMax !== undefined && !Number.isNaN(rawPriceMax) ? rawPriceMax : undefined
  const [searchInput, setSearchInput] = useState(search)
  const [priceMinInput, setPriceMinInput] = useState(priceMin?.toString() || '')
  const [priceMaxInput, setPriceMaxInput] = useState(priceMax?.toString() || '')
  const [showPriceFilter, setShowPriceFilter] = useState(priceMin !== undefined || priceMax !== undefined)
  const [selectedService, setSelectedService] = useState<Service | null>(null)
  const [isOrderModalOpen, setIsOrderModalOpen] = useState(false)
  const { isAuthenticated } = useAuth()
  const navigate = useNavigate()
  const searchInputRef = useRef<HTMLInputElement>(null)

  // Debounce search input → sync to URL after 300ms
  useEffect(() => {
    const timer = setTimeout(() => {
      setSearchParams((prev) => {
        const next = new URLSearchParams(prev)
        if (searchInput.trim()) {
          next.set('search', searchInput.trim())
        } else {
          next.delete('search')
        }
        return next
      })
    }, 300)
    return () => clearTimeout(timer)
  }, [searchInput, setSearchParams])

  // Sync search input when URL changes externally (e.g. back button)
  useEffect(() => {
    const urlSearch = searchParams.get('search') || ''
    if (urlSearch !== searchInput.trim()) {
      setSearchInput(urlSearch)
    }
    // Only react to URL changes, not input changes
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchParams])

  const setSelectedRegion = (region: 'eu' | 'us') => {
    setSearchParams((prev) => {
      const next = new URLSearchParams(prev)
      if (region !== 'eu') {
        next.set('region', region)
      } else {
        next.delete('region')
      }
      return next
    })
  }

  const applyPriceFilter = () => {
    setSearchParams((prev) => {
      const next = new URLSearchParams(prev)
      const min = priceMinInput.trim() ? Number(priceMinInput.trim()) : undefined
      const max = priceMaxInput.trim() ? Number(priceMaxInput.trim()) : undefined
      if (min && min > 0) {
        next.set('price_min', String(min))
      } else {
        next.delete('price_min')
      }
      if (max && max > 0) {
        next.set('price_max', String(max))
      } else {
        next.delete('price_max')
      }
      return next
    })
  }

  const clearFilter = (key: string) => {
    setSearchParams((prev) => {
      const next = new URLSearchParams(prev)
      if (key === 'search') {
        next.delete('search')
        setSearchInput('')
      } else if (key === 'price') {
        next.delete('price_min')
        next.delete('price_max')
        setPriceMinInput('')
        setPriceMaxInput('')
      } else if (key === 'category') {
        next.delete('category')
      }
      return next
    })
  }

  const clearAllFilters = () => {
    setSearchParams((prev) => {
      const next = new URLSearchParams(prev)
      next.delete('search')
      next.delete('price_min')
      next.delete('price_max')
      next.delete('category')
      setSearchInput('')
      setPriceMinInput('')
      setPriceMaxInput('')
      return next
    })
  }

  const activeFilterCount = [
    search,
    selectedCategory !== 'all' ? selectedCategory : '',
    priceMin !== undefined ? 'min' : '',
    priceMax !== undefined ? 'max' : '',
  ].filter(Boolean).length

  const setSelectedGameId = (gameId: string | null) => {
    setSearchParams((prev) => {
      const next = new URLSearchParams(prev)
      if (gameId) {
        next.set('game', gameId)
      } else {
        next.delete('game')
      }
      next.delete('category')
      return next
    })
  }

  const setSelectedCategory = (category: string) => {
    setSearchParams((prev) => {
      const next = new URLSearchParams(prev)
      if (category && category !== 'all') {
        next.set('category', category)
      } else {
        next.delete('category')
      }
      return next
    })
  }

  // Fetch games from API
  const { data: gamesResponse, isLoading: gamesLoading } = useQuery({
    queryKey: ['games'],
    queryFn: () => gamesApi.list(),
    staleTime: 60_000,
  })
  const games: Game[] = gamesResponse?.data || []

  // Fetch categories from API (data-driven, replaces hard-coded array)
  const { data: categoriesResponse } = useQuery({
    queryKey: ['categories', selectedGameId],
    queryFn: () => categoriesApi.list(selectedGameId || undefined),
    enabled: selectedGameId !== null,
    staleTime: 5 * 60 * 1000,
  })
  const apiCategories: Category[] = categoriesResponse?.data || []

  // Build tab list: static before + dynamic API categories + static after
  const categories: TabDef[] = [
    ...STATIC_TABS_BEFORE,
    ...apiCategories.map((c) => ({
      id: c.slug,
      name: c.name,
      icon: c.icon,
      service_count: c.service_count,
    })),
    ...STATIC_TABS_AFTER,
  ]

  const resolveImageUrl = (url: string | null) => {
    if (!url) return null
    if (url.startsWith('http')) return url
    return `${API_URL}${url}`
  }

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
    queryKey: ['services', selectedCategory, selectedGameId, search, priceMin, priceMax, selectedRegion],
    queryFn: () =>
      servicesApi.list(
        selectedCategory !== 'all' && selectedCategory !== 'bundles' && selectedCategory !== 'custom_order' ? selectedCategory : undefined,
        selectedGameId || undefined,
        search || undefined,
        priceMin,
        priceMax,
        selectedRegion,
      ),
    enabled: selectedCategory !== 'bundles' && selectedCategory !== 'custom_order' && selectedGameId !== null,
    staleTime: 0,
    gcTime: 0,
    refetchOnMount: 'always',
    refetchOnWindowFocus: true,
  })

  const { data: bundlesData, isLoading: bundlesLoading } = useQuery({
    queryKey: ['bundles', selectedGameId],
    queryFn: () => marketingApi.getBundles('eu', selectedGameId || undefined),
    enabled: (selectedCategory === 'bundles' || selectedCategory === 'all') && selectedGameId !== null,
    staleTime: 0,
    gcTime: 0,
    refetchOnMount: 'always',
    refetchOnWindowFocus: true,
  })

  const { data: flashSalesData } = useQuery({
    queryKey: ['flashSales', 'active'],
    queryFn: () => marketingApi.getFlashSales(),
    staleTime: 60_000,
  })

  const services: Service[] = apiServices?.data || []
  const activeFlashSales: FlashSale[] = flashSalesData?.data?.flash_sales || []

  const getFlashSaleForService = (service: Service): FlashSale | null => {
    const now = new Date()
    for (const sale of activeFlashSales) {
      if (!sale.is_active) continue
      const starts = new Date(sale.starts_at)
      const ends = new Date(sale.ends_at)
      if (starts > now || ends <= now) continue
      if (sale.applies_to === 'all') return sale
      if (sale.applies_to === 'category' && sale.category === service.category) return sale
      if (sale.applies_to === 'services' && sale.service_ids?.includes(service.id)) return sale
    }
    return null
  }

  const filteredServices =
    selectedCategory === 'all'
      ? services
      : services.filter((s) => s.category === selectedCategory)

  // Group services by category for sectioned display
  const servicesByCategory: Map<string, Service[]> = new Map()
  for (const service of services) {
    const existing = servicesByCategory.get(service.category) || []
    existing.push(service)
    servicesByCategory.set(service.category, existing)
  }

  const formatGold = (amount: number) => {
    if (amount >= 1000000) {
      return `${(amount / 1000000).toFixed(1)}M`
    }
    return `${(amount / 1000).toFixed(0)}K`
  }

  const getPrice = (service: Service) => {
    return selectedRegion === 'eu' ? service.price_eu : service.price_us
  }

  const getDiscountedPrice = (service: Service, sale: FlashSale): number => {
    const price = getPrice(service)
    if (sale.discount_type === 'percentage') {
      return Math.floor(price * (1 - sale.discount_value / 100))
    }
    return Math.max(0, price - sale.discount_value)
  }

  const handleOrder = (service: Service) => {
    setSelectedService(service)
    setIsOrderModalOpen(true)
  }

  const handleGameSelect = (gameId: string) => {
    const game = games.find(g => g.id === gameId)
    if (game?.is_active) {
      setSelectedGameId(gameId)
    }
  }

  const handleBackToGames = () => {
    setSearchParams({})
  }

  // Game Selection View
  if (!selectedGameId) {
    return (
      <div className="py-8 sm:py-12">
        <div className="container mx-auto px-4">
          <div className="text-center mb-8 sm:mb-12">
            <h1 className="text-2xl sm:text-4xl font-bold mb-3 sm:mb-4">Select Your Game</h1>
            <p className="text-sm sm:text-base text-gray-400 max-w-2xl mx-auto">
              Choose your game to browse our boosting services
            </p>
          </div>

          {gamesLoading ? (
            <div className="flex justify-center py-12">
              <InfinityLoader size="lg" color="gold" />
            </div>
          ) : games.length === 0 ? (
            <div className="text-center py-12 text-gray-400">
              No games available at the moment. Check back soon!
            </div>
          ) : (
            <div className={`grid grid-cols-1 ${games.length > 1 ? 'md:grid-cols-2' : ''} gap-6 max-w-3xl mx-auto justify-center`}>
              {games.map((game, index) => (
                <div
                  key={game.id}
                  onClick={() => handleGameSelect(game.id)}
                  className={`group relative rounded-xl h-64 sm:h-80 overflow-hidden transition-all duration-300 bg-black ${
                    game.is_active
                      ? 'cursor-pointer hover:scale-105 hover:shadow-2xl hover:shadow-wow-gold/20 hover:ring-2 hover:ring-wow-gold'
                      : 'cursor-not-allowed'
                  }`}
                >
                  {/* Background image */}
                  <div
                    className={`absolute inset-0 ${!game.is_active ? 'grayscale' : ''}`}
                    style={{
                      backgroundImage: `url("${resolveImageUrl(game.image_url) || ''}")`,
                      backgroundSize: 'cover',
                      backgroundPosition: 'center',
                    }}
                  />

                  {/* Dark gradient overlay */}
                  <div
                    className="absolute inset-0"
                    style={{
                      background: game.is_active
                        ? 'linear-gradient(to top, rgba(0,0,0,0.85) 0%, rgba(0,0,0,0.3) 50%, transparent 100%)'
                        : 'linear-gradient(to top, rgba(0,0,0,0.9) 0%, rgba(0,0,0,0.5) 50%, rgba(0,0,0,0.3) 100%)'
                    }}
                  />

                  {/* POPULAR badge on first game */}
                  {index === 0 && game.is_active && (
                    <div className="absolute top-3 right-3 z-20 bg-wow-gold text-black text-xs font-bold px-2.5 py-1 rounded-full shadow-lg">
                      POPULAR
                    </div>
                  )}

                  {/* Coming Soon overlay for disabled games */}
                  {!game.is_active && (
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
                    {game.subtitle && (
                      <p className="text-wow-gold text-lg sm:text-xl font-semibold">
                        {game.subtitle}
                      </p>
                    )}

                    {game.is_active && (
                      <div className="mt-4">
                        <span className="inline-flex items-center gap-2 bg-black/60 backdrop-blur-md border border-wow-gold/40 text-wow-gold text-sm sm:text-base px-5 py-2.5 rounded-lg font-bold group-hover:bg-wow-gold group-hover:text-black transition-all duration-300 shadow-[0_0_15px_rgba(255,209,0,0.2)] w-fit">
                          Browse Services
                          <ChevronRight className="w-4 h-4 transition-transform group-hover:translate-x-1" />
                        </span>
                      </div>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}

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
  const currentGame = games.find(g => g.id === selectedGameId)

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
            className="flex items-center gap-2 text-gray-400 hover:text-wow-gold transition-colors mb-4 min-h-[44px]"
          >
            <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 19l-7-7 7-7" />
            </svg>
            Back to Games
          </button>

          <div className="text-center">
            <div className="inline-flex items-center gap-2 bg-wow-accent/50 rounded-full px-4 py-1 mb-3">
              <span className="text-wow-gold font-semibold">{currentGame?.name}</span>
              {currentGame?.subtitle && (
                <>
                  <span className="text-gray-400">|</span>
                  <span className="text-white">{currentGame.subtitle}</span>
                </>
              )}
            </div>
            <h1 className="text-2xl sm:text-4xl font-bold mb-3 sm:mb-4">Our Services</h1>
            <p className="text-sm sm:text-base text-gray-400 max-w-2xl mx-auto">
              Browse our complete catalog of boosting services. All prices are in WoW gold.
            </p>
          </div>
        </div>

        {/* Search & Filters */}
        <div className="mb-6">
          {/* Search Input */}
          <div className="relative mb-4">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-5 h-5 text-gray-400 pointer-events-none" aria-hidden="true" />
            <input
              ref={searchInputRef}
              type="text"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  setSearchParams((prev) => {
                    const next = new URLSearchParams(prev)
                    if (searchInput.trim()) next.set('search', searchInput.trim())
                    else next.delete('search')
                    return next
                  })
                }
              }}
              placeholder="Search services..."
              className="input w-full pl-10 pr-10 min-h-[44px]"
              aria-label="Search services"
            />
            {searchInput && (
              <button
                onClick={() => {
                  setSearchInput('')
                  clearFilter('search')
                  searchInputRef.current?.focus()
                }}
                className="absolute right-3 top-1/2 -translate-y-1/2 text-gray-400 hover:text-white transition-colors min-w-[44px] min-h-[44px] flex items-center justify-center"
                aria-label="Clear search"
              >
                <X className="w-4 h-4" />
              </button>
            )}
          </div>

          {/* Price Range Filter Toggle + Inputs */}
          <div className="flex flex-wrap items-center gap-3 mb-4">
            <button
              onClick={() => setShowPriceFilter(!showPriceFilter)}
              className={`px-3 py-2 min-h-[44px] rounded-lg text-sm transition-colors ${
                showPriceFilter || priceMin !== undefined || priceMax !== undefined
                  ? 'bg-wow-gold/20 text-wow-gold border border-wow-gold/40'
                  : 'bg-wow-card hover:bg-wow-accent text-gray-300'
              }`}
            >
              Price Range {(priceMin !== undefined || priceMax !== undefined) ? '(Active)' : ''}
            </button>
            {showPriceFilter && (
              <div className="flex items-center gap-2 flex-wrap">
                <input
                  type="number"
                  value={priceMinInput}
                  onChange={(e) => setPriceMinInput(e.target.value)}
                  onBlur={applyPriceFilter}
                  onKeyDown={(e) => { if (e.key === 'Enter') applyPriceFilter() }}
                  placeholder="Min gold"
                  className="input w-28 min-h-[44px] text-sm"
                  min={0}
                  aria-label="Minimum price in gold"
                />
                <span className="text-gray-400 text-sm">to</span>
                <input
                  type="number"
                  value={priceMaxInput}
                  onChange={(e) => setPriceMaxInput(e.target.value)}
                  onBlur={applyPriceFilter}
                  onKeyDown={(e) => { if (e.key === 'Enter') applyPriceFilter() }}
                  placeholder="Max gold"
                  className="input w-28 min-h-[44px] text-sm"
                  min={0}
                  aria-label="Maximum price in gold"
                />
                <button
                  onClick={applyPriceFilter}
                  className="px-3 py-2 min-h-[44px] bg-wow-gold text-black rounded-lg text-sm font-medium hover:bg-yellow-400 transition-colors"
                >
                  Apply
                </button>
              </div>
            )}
          </div>

          {/* Active Filter Pills */}
          {activeFilterCount > 0 && (
            <div className="flex flex-wrap items-center gap-2 mb-4">
              {search && (
                <span className="inline-flex items-center gap-1 px-3 py-1 rounded-full bg-wow-gold/20 text-wow-gold text-sm">
                  Search: &ldquo;{search}&rdquo;
                  <button onClick={() => clearFilter('search')} aria-label="Clear search filter" className="ml-1 hover:text-white transition-colors">
                    <X className="w-3.5 h-3.5" />
                  </button>
                </span>
              )}
              {selectedCategory !== 'all' && (
                <span className="inline-flex items-center gap-1 px-3 py-1 rounded-full bg-wow-gold/20 text-wow-gold text-sm">
                  Category: {categories.find((c) => c.id === selectedCategory)?.name || selectedCategory}
                  <button onClick={() => clearFilter('category')} aria-label="Clear category filter" className="ml-1 hover:text-white transition-colors">
                    <X className="w-3.5 h-3.5" />
                  </button>
                </span>
              )}
              {(priceMin !== undefined || priceMax !== undefined) && (
                <span className="inline-flex items-center gap-1 px-3 py-1 rounded-full bg-wow-gold/20 text-wow-gold text-sm">
                  {priceMin !== undefined && priceMax !== undefined
                    ? `Price: ${formatGold(priceMin)}g – ${formatGold(priceMax)}g`
                    : priceMin !== undefined
                      ? `Min: ${formatGold(priceMin)}g`
                      : `Max: ${formatGold(priceMax!)}g`}
                  <button onClick={() => clearFilter('price')} aria-label="Clear price filter" className="ml-1 hover:text-white transition-colors">
                    <X className="w-3.5 h-3.5" />
                  </button>
                </span>
              )}
              {activeFilterCount >= 2 && (
                <button
                  onClick={clearAllFilters}
                  className="px-3 py-1 rounded-full text-sm text-gray-400 hover:text-white hover:bg-wow-accent/50 transition-colors"
                >
                  Clear All
                </button>
              )}
            </div>
          )}
        </div>

        {/* Category Tabs & Region */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 mb-6 sm:mb-8">
          {/* Category Tabs - scrollable on mobile */}
          <nav className="overflow-x-auto -mx-4 px-4 sm:mx-0 sm:px-0" aria-label="Service categories">
            <div className="flex gap-2 min-w-max" role="tablist">
              {categories.map((cat) => (
                <button
                  key={cat.id}
                  id={`tab-${cat.id}`}
                  role="tab"
                  aria-selected={selectedCategory === cat.id}
                  aria-controls="services-tabpanel"
                  onClick={() => setSelectedCategory(cat.id)}
                  className={`px-3 sm:px-4 py-2.5 sm:py-2 min-h-[44px] rounded-lg transition-colors whitespace-nowrap text-sm sm:text-base ${
                    selectedCategory === cat.id
                      ? 'bg-wow-gold text-black'
                      : 'bg-wow-card hover:bg-wow-accent'
                  }`}
                >
                  <span className="mr-1 sm:mr-2" aria-hidden="true">{cat.icon}</span>
                  {cat.name}
                  {cat.service_count !== undefined && cat.service_count > 0 && (
                    <span
                      className={`ml-1.5 text-xs px-1.5 py-0.5 rounded-full ${
                        selectedCategory === cat.id
                          ? 'bg-black/20 text-black'
                          : 'bg-wow-accent text-gray-300'
                      }`}
                    >
                      {cat.service_count}
                    </span>
                  )}
                </button>
              ))}
            </div>
          </nav>

          {/* Region Selector */}
          <div className="flex items-center gap-2">
            <span className="text-sm sm:text-base text-gray-400">Region:</span>
            <div className="flex gap-1">
              <button
                onClick={() => setSelectedRegion('eu')}
                className={`px-3 py-1.5 min-h-[44px] rounded-lg text-sm font-medium transition-colors ${
                  selectedRegion === 'eu'
                    ? 'bg-wow-gold text-black'
                    : 'bg-wow-card hover:bg-wow-accent text-gray-300'
                }`}
                aria-label="EU region"
                aria-pressed={selectedRegion === 'eu'}
              >
                EU
              </button>
              <button
                onClick={() => setSelectedRegion('us')}
                className={`px-3 py-1.5 min-h-[44px] rounded-lg text-sm font-medium transition-colors ${
                  selectedRegion === 'us'
                    ? 'bg-wow-gold text-black'
                    : 'bg-wow-card hover:bg-wow-accent text-gray-300'
                }`}
                aria-label="US region"
                aria-pressed={selectedRegion === 'us'}
              >
                US
              </button>
            </div>
          </div>
        </div>

        {/* Tab content panel */}
        <div role="tabpanel" id="services-tabpanel" aria-labelledby={`tab-${selectedCategory}`}>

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
                      <InfinityLoader size="sm" color="gold" />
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

        {/* Services Display (not shown when only bundles or custom_order is selected) */}
        {selectedCategory !== 'bundles' && selectedCategory !== 'custom_order' && !isLoading && (
          <>
            {selectedCategory === 'all' ? (
              apiCategories.length > 0 ? (
                /* Grouped display: one section per category */
                apiCategories
                  .filter((cat) => (servicesByCategory.get(cat.slug)?.length ?? 0) > 0)
                  .map((cat) => {
                    const catServices = servicesByCategory.get(cat.slug) || []
                    return (
                      <section key={cat.slug} className="mb-8" aria-label={`${cat.name} services`}>
                        <h2 className="text-xl font-bold mb-4 flex items-center">
                          <span className="mr-2" aria-hidden="true">{cat.icon}</span>
                          {cat.name}
                          <span className="ml-2 text-sm font-normal text-gray-400 bg-wow-accent px-2 py-0.5 rounded-full">
                            {catServices.length}
                          </span>
                        </h2>
                        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-4 sm:gap-6">
                          {catServices.map((service) => {
                            const sale = getFlashSaleForService(service)
                            return (
                              <ServiceCard
                                key={service.id}
                                service={service}
                                categoryName={cat.name}
                                categoryIcon={cat.icon}
                                formattedPrice={formatGold(getPrice(service))}
                                regionLabel={`${selectedRegion.toUpperCase()} Server`}
                                onOrder={handleOrder}
                                isAuthenticated={isAuthenticated}
                                apiUrl={import.meta.env.VITE_API_URL}
                                flashSale={sale}
                                discountedPrice={sale ? formatGold(getDiscountedPrice(service, sale)) : undefined}
                              />
                            )
                          })}
                        </div>
                      </section>
                    )
                  })
              ) : services.length > 0 ? (
                /* Fallback flat grid when categories API unavailable */
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-4 sm:gap-6">
                  {services.map((service) => {
                    const sale = getFlashSaleForService(service)
                    return (
                      <ServiceCard
                        key={service.id}
                        service={service}
                        formattedPrice={formatGold(getPrice(service))}
                        regionLabel={`${selectedRegion.toUpperCase()} Server`}
                        onOrder={handleOrder}
                        isAuthenticated={isAuthenticated}
                        apiUrl={import.meta.env.VITE_API_URL}
                        flashSale={sale}
                        discountedPrice={sale ? formatGold(getDiscountedPrice(service, sale)) : undefined}
                      />
                    )
                  })}
                </div>
              ) : null
            ) : (
              /* Single category display */
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-4 sm:gap-6">
                {filteredServices.map((service) => {
                  const sale = getFlashSaleForService(service)
                  return (
                    <ServiceCard
                      key={service.id}
                      service={service}
                      categoryName={categories.find((c) => c.id === service.category)?.name}
                      categoryIcon={categories.find((c) => c.id === service.category)?.icon}
                      formattedPrice={formatGold(getPrice(service))}
                      regionLabel={`${selectedRegion.toUpperCase()} Server`}
                      onOrder={handleOrder}
                      isAuthenticated={isAuthenticated}
                      apiUrl={import.meta.env.VITE_API_URL}
                      flashSale={sale}
                      discountedPrice={sale ? formatGold(getDiscountedPrice(service, sale)) : undefined}
                    />
                  )
                })}
              </div>
            )}
          </>
        )}

        {(isLoading || bundlesLoading) && (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-4 sm:gap-6 mt-6">
            {[1, 2, 3, 4, 5, 6, 7, 8].map((n) => (
              <div key={n} className="card p-4 sm:p-6 min-h-[300px] flex flex-col animate-pulse bg-wow-card/60 border border-midnight-purple/10">
                <div className="w-full h-32 bg-midnight-void/50 rounded-lg mb-4" />
                <div className="h-6 bg-midnight-void/50 rounded w-3/4 mb-3" />
                <div className="h-4 bg-midnight-void/50 rounded w-full mb-2" />
                <div className="h-4 bg-midnight-void/50 rounded w-5/6 mb-4" />
                <div className="flex justify-between items-center mt-auto pt-4">
                  <div className="h-8 bg-midnight-void/50 rounded w-1/3" />
                  <div className="h-8 bg-midnight-void/50 rounded w-1/4" />
                </div>
              </div>
            ))}
          </div>
        )}

        {!isLoading && !bundlesLoading && selectedCategory === 'bundles' && (!bundlesData?.data?.bundles || bundlesData.data.bundles.length === 0) && (
          <div className="text-center py-12 text-gray-400">
            No bundles available right now. Check back soon!
          </div>
        )}

        {!isLoading && selectedCategory !== 'bundles' && selectedCategory !== 'custom_order' && services.length === 0 && (
          <div className="text-center py-12 text-gray-400">
            {search ? (
              <div>
                <p className="text-lg mb-2">No results for &ldquo;{search}&rdquo;</p>
                <p className="text-sm">Try a different search term or clear your filters.</p>
                <button
                  onClick={clearAllFilters}
                  className="mt-4 px-4 py-2 min-h-[44px] bg-wow-card hover:bg-wow-accent rounded-lg text-sm transition-colors"
                >
                  Clear All Filters
                </button>
              </div>
            ) : (priceMin !== undefined || priceMax !== undefined) ? (
              <div>
                <p className="text-lg mb-2">No services match your price range</p>
                <p className="text-sm">Try adjusting or clearing your price filter.</p>
                <button
                  onClick={() => clearFilter('price')}
                  className="mt-4 px-4 py-2 min-h-[44px] bg-wow-card hover:bg-wow-accent rounded-lg text-sm transition-colors"
                >
                  Clear Price Filter
                </button>
              </div>
            ) : (
              <p>No services found in this category.</p>
            )}
          </div>
        )}

        </div>{/* End tabpanel */}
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
