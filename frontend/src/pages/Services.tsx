import { formatGoldCompact } from '../utils/format'
import { useState, useEffect } from 'react'
import { useQuery } from '@tanstack/react-query'
import { servicesApi, categoriesApi, marketingApi, gamesApi, Service, Category, Bundle, Game, FlashSale } from '../services/api'
import { customerApi } from '../services/api/customer'
import { useAuth } from '../context/AuthContext'
import { useRegion } from '../hooks/useRegion'
import OrderModal from '../components/OrderModal'
import BundleCard from '../components/BundleCard'
import ServiceCard from '../components/ServiceCard'
import { SEO } from '../components/SEO'
import { useSearchParams } from 'react-router'
import { getRegionPrice } from '../types/region'
import { afterLoyalty, salePrice } from '../utils/price'
import { loginAndGoTo } from '../utils/discordLogin'
import { deadline } from './booster/shared/RollCountdown'

import GameSelector from './GameSelector'
import CustomOrderForm from './CustomOrderForm'
import ServicesFilters from './ServicesFilters'
import type { TabDef } from './ServicesFilters'
import ServicesCategoryNav from './ServicesCategoryNav'

const STATIC_TABS_BEFORE: TabDef[] = [
  { id: 'all', name: 'All Services', icon: '\uD83C\uDFAE' },
  { id: 'bundles', name: 'Bundles', icon: '\uD83D\uDCE6' },
]
const STATIC_TABS_AFTER: TabDef[] = [
  { id: 'custom_order', name: 'Custom Order', icon: '\u2728' },
]


function Services() {
  const [searchParams, setSearchParams] = useSearchParams()
  const [selectedRegion, setSelectedRegion] = useRegion()
  const selectedGameId = searchParams.get('game') || null
  const selectedCategory = searchParams.get('category') || 'all'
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
  const { isAuthenticated, isUnread } = useAuth()

  // Debounce search input -> sync to URL after 300ms
  useEffect(() => {
    if (searchInput.trim() === search) return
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
  }, [search, searchInput, setSearchParams])

  // Sync search input when URL changes externally (e.g. back button)
  useEffect(() => {
    const urlSearch = searchParams.get('search') || ''
    if (urlSearch !== searchInput.trim()) {
      setSearchInput(urlSearch)
    }
    // Only react to URL changes, not input changes
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchParams])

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

  const handleGameSelect = (gameId: string) => {
    const game = games.find(g => g.id === gameId)
    if (game?.is_active) {
      setSelectedGameId(gameId)
    }
  }

  const handleBackToGames = () => {
    setSearchParams({})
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
    queryKey: ['bundles', selectedGameId, selectedRegion],
    queryFn: () => marketingApi.getBundles(selectedRegion, selectedGameId || undefined),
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

  // Fetch customer discount preview (only when authenticated)
  const { data: discountPreviewData } = useQuery({
    queryKey: ['customer-discount-preview'],
    queryFn: () => customerApi.getDiscountPreview(),
    staleTime: 5 * 60 * 1000,
    enabled: isAuthenticated,
  })
  const loyaltyDiscount = discountPreviewData?.data?.discount_percentage || 0
  const loyaltyTierDisplay = discountPreviewData?.data?.tier_display || ''
  const loyaltyTierColor = discountPreviewData?.data?.color || ''

  const services: Service[] = apiServices?.data || []
  const activeFlashSales: FlashSale[] = flashSalesData?.data?.flash_sales || []

  const getFlashSaleForService = (service: Service): FlashSale | null => {
    const now = new Date()
    for (const sale of activeFlashSales) {
      if (!sale.is_active) continue
      const starts = deadline(sale.starts_at)
      const ends = deadline(sale.ends_at)
      if (starts > now || ends <= now) continue
      if (sale.applies_to === 'all') return sale
      if (sale.applies_to === 'category' && sale.category === service.category) return sale
      if (sale.applies_to === 'services' && sale.service_ids?.includes(service.id)) return sale
    }
    return null
  }

  // Filter out services unavailable in the selected region (price === 0)
  const regionAvailableServices = services.filter((s) => getRegionPrice(s, selectedRegion) > 0)

  const filteredServices =
    selectedCategory === 'all'
      ? regionAvailableServices
      : regionAvailableServices.filter((s) => s.category === selectedCategory)

  // Group services by category for sectioned display
  const servicesByCategory: Map<string, Service[]> = new Map()
  for (const service of regionAvailableServices) {
    const existing = servicesByCategory.get(service.category) || []
    existing.push(service)
    servicesByCategory.set(service.category, existing)
  }

  const getPrice = (service: Service) => {
    return getRegionPrice(service, selectedRegion)
  }

  const getLoyaltyPrice = (service: Service): number => afterLoyalty(getPrice(service), loyaltyDiscount)

  const getDiscountedPrice = (service: Service, sale: FlashSale): number =>
    afterLoyalty(salePrice(getPrice(service), sale), loyaltyDiscount)

  const handleOrder = (service: Service) => {
    if (!isAuthenticated) {
      const here = new URLSearchParams(searchParams)
      here.set('order', service.id)
      loginAndGoTo(`/services?${here}`)
      return
    }
    setSelectedService(service)
    setIsOrderModalOpen(true)
  }

  // Who signed in to order a service goes on with it, once: after that the address is the one of the catalogue
  const wanted = isAuthenticated ? services.find((service) => service.id === searchParams.get('order')) : undefined
  useEffect(() => {
    if (!wanted) return
    handleOrder(wanted)
    setSearchParams((prev) => {
      const next = new URLSearchParams(prev)
      next.delete('order')
      return next
    }, { replace: true })
  }, [wanted]) // eslint-disable-line react-hooks/exhaustive-deps

  // Game Selection View
  if (!selectedGameId) {
    return (
      <GameSelector
        games={games}
        gamesLoading={gamesLoading}
        onGameSelect={handleGameSelect}
      />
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
        <ServicesFilters
          searchInput={searchInput}
          onSearchInputChange={setSearchInput}
          onSearchSubmit={() => {
            setSearchParams((prev) => {
              const next = new URLSearchParams(prev)
              if (searchInput.trim()) next.set('search', searchInput.trim())
              else next.delete('search')
              return next
            })
          }}
          onClearSearch={() => {
            setSearchInput('')
            clearFilter('search')
          }}
          showPriceFilter={showPriceFilter}
          onTogglePriceFilter={() => setShowPriceFilter(!showPriceFilter)}
          priceMinInput={priceMinInput}
          onPriceMinChange={setPriceMinInput}
          priceMaxInput={priceMaxInput}
          onPriceMaxChange={setPriceMaxInput}
          onApplyPriceFilter={applyPriceFilter}
          search={search}
          selectedCategory={selectedCategory}
          categories={categories}
          priceMin={priceMin}
          priceMax={priceMax}
          activeFilterCount={activeFilterCount}
          onClearFilter={clearFilter}
          onClearAllFilters={clearAllFilters}
          formatGold={formatGoldCompact}
        />

        {/* Category Tabs & Region */}
        <ServicesCategoryNav
          categories={categories}
          selectedCategory={selectedCategory}
          onCategorySelect={setSelectedCategory}
          selectedRegion={selectedRegion}
          onRegionChange={setSelectedRegion}
        />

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
          <CustomOrderForm
            selectedRegion={selectedRegion}
            onRegionChange={setSelectedRegion}
          />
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
                                formattedPrice={formatGoldCompact(getPrice(service))}
                                regionLabel={`${selectedRegion.toUpperCase()} server`}
                                onOrder={handleOrder}
                                isAuthenticated={isAuthenticated}
                                isUnread={isUnread}
                                apiUrl={import.meta.env.VITE_API_URL}
                                flashSale={sale}
                                discountedPrice={sale ? formatGoldCompact(getDiscountedPrice(service, sale)) : undefined}
                                loyaltyDiscount={loyaltyDiscount}
                                loyaltyTierDisplay={loyaltyTierDisplay}
                                loyaltyTierColor={loyaltyTierColor}
                                loyaltyPrice={!sale && loyaltyDiscount > 0 ? formatGoldCompact(getLoyaltyPrice(service)) : undefined}
                              />
                            )
                          })}
                        </div>
                      </section>
                    )
                  })
              ) : regionAvailableServices.length > 0 ? (
                /* Fallback flat grid when categories API unavailable */
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-4 sm:gap-6">
                  {regionAvailableServices.map((service) => {
                    const sale = getFlashSaleForService(service)
                    return (
                      <ServiceCard
                        key={service.id}
                        service={service}
                        formattedPrice={formatGoldCompact(getPrice(service))}
                        regionLabel={`${selectedRegion.toUpperCase()} server`}
                        onOrder={handleOrder}
                        isAuthenticated={isAuthenticated}
                        isUnread={isUnread}
                        apiUrl={import.meta.env.VITE_API_URL}
                        flashSale={sale}
                        discountedPrice={sale ? formatGoldCompact(getDiscountedPrice(service, sale)) : undefined}
                        loyaltyDiscount={loyaltyDiscount}
                        loyaltyTierDisplay={loyaltyTierDisplay}
                        loyaltyTierColor={loyaltyTierColor}
                        loyaltyPrice={!sale && loyaltyDiscount > 0 ? formatGoldCompact(getLoyaltyPrice(service)) : undefined}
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
                      formattedPrice={formatGoldCompact(getPrice(service))}
                      regionLabel={`${selectedRegion.toUpperCase()} server`}
                      onOrder={handleOrder}
                      isAuthenticated={isAuthenticated}
                      isUnread={isUnread}
                      apiUrl={import.meta.env.VITE_API_URL}
                      flashSale={sale}
                      discountedPrice={sale ? formatGoldCompact(getDiscountedPrice(service, sale)) : undefined}
                      loyaltyDiscount={loyaltyDiscount}
                      loyaltyTierDisplay={loyaltyTierDisplay}
                      loyaltyTierColor={loyaltyTierColor}
                      loyaltyPrice={!sale && loyaltyDiscount > 0 ? formatGoldCompact(getLoyaltyPrice(service)) : undefined}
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

      {/* Order Modal. Closed, it stays: opened again, it asks for the same order until the API answers. Each service has
          its own, or what was written for one would be in another. It goes where a Custom Order is written: an answer that comes
          late would take them away from it (useGoToOrder.ts). */}
      {selectedService && selectedCategory !== 'custom_order' && (
        <OrderModal
          key={selectedService.id}
          service={selectedService}
          region={selectedRegion}
          isOpen={isOrderModalOpen}
          onClose={() => setIsOrderModalOpen(false)}
        />
      )}
      </div>
    </>
  )
}

export default Services
