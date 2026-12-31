import { formatGold } from '../utils/format'
import { useState, useEffect } from 'react'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { servicesApi, categoriesApi, marketingApi, gamesApi, categoryName, WORK_CATEGORIES, Service, Category, Bundle, Game, FlashSale } from '../services/api'
import { customerApi } from '../services/api/customer'
import { useAuth } from '../context/AuthContext'
import { useNextRuns } from '../hooks/useNextRuns'
import { useRegion } from '../hooks/useRegion'
import EmptyState from '../components/EmptyState'
import InfinityLoader from '../components/InfinityLoader'
import OrderModal from '../components/OrderModal'
import BundleCard from '../components/BundleCard'
import ServiceCard from '../components/ServiceCard'
import { SEO } from '../components/SEO'
import BackLink from '../components/ui/BackLink'
import { FailedQuery } from '../components/ui/QueryError'
import { ROUTES } from '../constants/routes'
import { Link, useSearchParams } from 'react-router'
import { getRegionPrice, REGION_LABELS } from '../types/region'
import { categoryIcon } from '../utils/categories'
import { afterLoyalty, saleOf, salePrice } from '../utils/price'
import { loginAndGoTo } from '../utils/discordLogin'

import GameSelector from './GameSelector'
import CustomOrderForm from './CustomOrderForm'
import ServicesFilters from './ServicesFilters'
import ServicesCategoryNav, { type TabDef } from './ServicesCategoryNav'

const GRID = 'grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-4 sm:gap-6'
/** The tabs that are not of a kind of service. */
const OTHER_TABS = ['bundles', 'custom_order']

/** A raid is sold by the seat, and its runs have a list of their own. */
function AboutRaids() {
  return (
    <p className="mb-4 text-sm sm:text-base text-gray-400">
      Raids are sold by the seat, in scheduled runs.{' '}
      <Link to={ROUTES.raids} className="inline-flex min-h-[44px] items-center text-wow-gold hover:underline">See all raid runs</Link>
    </p>
  )
}

function Services() {
  const [searchParams, setSearchParams] = useSearchParams()
  const gamesQuery = useQuery({
    queryKey: ['games'],
    queryFn: () => gamesApi.list(),
    staleTime: 60_000,
  })
  const games: Game[] = gamesQuery.data?.data || []
  // With one game there is nothing to choose. The one of the address can be gone, and it is not known until the API says them
  const gameOfAddress = searchParams.get('game') || null
  const selectedGameId = gameOfAddress && (games.length === 0 || games.some(({ id }) => id === gameOfAddress)) ? gameOfAddress
    : games.length === 1 ? games[0].id : null
  const [selectedRegion, setSelectedRegion, saidRegion] = useRegion()
  // The address can have one that is not sold any more
  const asked = searchParams.get('category') ?? ''
  const selectedCategory = [...OTHER_TABS, ...WORK_CATEGORIES].includes(asked) ? asked : 'all'
  const showsServices = !OTHER_TABS.includes(selectedCategory), showsBundles = selectedCategory === 'bundles' || selectedCategory === 'all'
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

  const clearFilter = (key: 'search' | 'price') => {
    setSearchParams((prev) => {
      const next = new URLSearchParams(prev)
      if (key === 'search') {
        next.delete('search')
        setSearchInput('')
      } else {
        next.delete('price_min')
        next.delete('price_max')
        setPriceMinInput('')
        setPriceMaxInput('')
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
      setSearchInput('')
      setPriceMinInput('')
      setPriceMaxInput('')
      return next
    })
  }

  const activeFilterCount = [
    search,
    priceMin !== undefined ? 'min' : '',
    priceMax !== undefined ? 'max' : '',
  ].filter(Boolean).length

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

  // What each category sells in the region. While another region is read, the tabs stay where they are
  const { data: categoriesResponse } = useQuery({
    queryKey: ['categories', selectedGameId, selectedRegion],
    queryFn: () => categoriesApi.list(selectedGameId || undefined, selectedRegion),
    enabled: selectedGameId !== null,
    staleTime: 5 * 60 * 1000,
    placeholderData: keepPreviousData,
  })
  const apiCategories: Category[] = categoriesResponse?.data || []

  // The category stays: whoever comes from a link to one chooses the game on their way
  const handleGameSelect = (gameId: string) => {
    setSearchParams((prev) => {
      const next = new URLSearchParams(prev)
      next.set('game', gameId)
      return next
    })
  }

  const servicesQuery = useQuery({
    queryKey: ['services', selectedCategory, selectedGameId, search, priceMin, priceMax, selectedRegion],
    queryFn: () =>
      servicesApi.list(
        selectedCategory !== 'all' ? selectedCategory : undefined,
        selectedGameId || undefined,
        search || undefined,
        priceMin,
        priceMax,
        selectedRegion,
      ),
    enabled: showsServices && selectedGameId !== null,
    staleTime: 0,
    gcTime: 0,
    refetchOnMount: 'always',
    refetchOnWindowFocus: true,
  })

  // Every tab asks for them: without one that is sold in the region they have no tab. While another region is read their tab stays, and not
  // their cards, which have the price of the one before
  const bundlesQuery = useQuery({
    queryKey: ['bundles', selectedGameId, selectedRegion],
    queryFn: () => marketingApi.getBundles(selectedRegion, selectedGameId || undefined),
    enabled: selectedGameId !== null,
    staleTime: 0,
    gcTime: 0,
    refetchOnMount: 'always',
    refetchOnWindowFocus: true,
    placeholderData: keepPreviousData,
  })
  const isReadingBundles = bundlesQuery.isLoading || bundlesQuery.isPlaceholderData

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

  const services: Service[] = servicesQuery.data?.data || []
  const lastBundles: Bundle[] = (bundlesQuery.data?.data?.bundles ?? []).filter((bundle: Bundle) => bundle.price > 0)
  const bundles = isReadingBundles ? [] : lastBundles
  const hasNoBundles = !!bundlesQuery.data && !isReadingBundles && bundles.length === 0
  // What could not be read keeps its tab too, or nobody would know that it failed
  const hasBundlesTab = lastBundles.length > 0 || (bundlesQuery.isFetched && (isReadingBundles || !bundlesQuery.data)) || selectedCategory === 'bundles'
  const activeFlashSales: FlashSale[] = flashSalesData?.data?.flash_sales || []

  const getFlashSaleForService = (service: Service): FlashSale | null => saleOf(service, activeFlashSales)

  // Filter out services unavailable in the selected region (price === 0)
  const regionAvailableServices = services.filter((s) => getRegionPrice(s, selectedRegion) > 0)

  const shown = selectedCategory === 'all'
    ? regionAvailableServices
    : regionAvailableServices.filter((s) => s.category === selectedCategory)
  const nextRun = useNextRuns(selectedRegion, shown.some((service) => service.raid_max_players))

  // Only the tabs with something inside for the region, and the one of the address
  const kinds: TabDef[] = apiCategories.map((c) => ({ id: c.slug, name: c.name, service_count: c.service_count }))
  if (showsServices && selectedCategory !== 'all' && !kinds.some(({ id }) => id === selectedCategory)) {
    kinds.push({ id: selectedCategory, name: categoryName(selectedCategory) })
  }
  const tabs: TabDef[] = [
    { id: 'all', name: 'All Services' },
    ...(hasBundlesTab ? [{ id: 'bundles', name: 'Bundles' }] : []),
    ...kinds.filter(({ id, service_count }) => id === selectedCategory || !!service_count),
    { id: 'custom_order', name: 'Custom Order' },
  ]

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

  const card = (service: Service) => {
    const sale = getFlashSaleForService(service)
    return (
      <ServiceCard
        key={service.id}
        service={service}
        region={selectedRegion}
        formattedPrice={formatGold(getPrice(service))}
        nextRun={nextRun(service.id)}
        isInItsTab={selectedCategory !== 'all'}
        onOrder={handleOrder}
        isAuthenticated={isAuthenticated}
        isUnread={isUnread}
        flashSale={sale}
        discountedPrice={sale ? formatGold(getDiscountedPrice(service, sale)) : undefined}
        loyaltyDiscount={loyaltyDiscount}
        loyaltyTierDisplay={loyaltyTierDisplay}
        loyaltyTierColor={loyaltyTierColor}
        loyaltyPrice={!sale && loyaltyDiscount > 0 ? formatGold(getLoyaltyPrice(service)) : undefined}
      />
    )
  }

  // Game Selection View
  if (!selectedGameId) {
    if (gamesQuery.isLoading) return <div className="flex justify-center py-24"><InfinityLoader size="lg" color="gold" /></div>
    if (gamesQuery.isLoadingError) return <div className="container mx-auto max-w-xl px-4 py-12"><FailedQuery query={gamesQuery} what="the games" /></div>
    return <GameSelector games={games} onGameSelect={handleGameSelect} />
  }

  // Services View
  const currentGame = games.find(g => g.id === selectedGameId)
  const here = REGION_LABELS[selectedRegion]
  const isFiltered = activeFilterCount > 0
  // What is shown is what the region sells. In All Services the bundles are something too, also when it is not known if there are any
  const hasNoServices = showsServices && !!servicesQuery.data && shown.length === 0 && (isFiltered || selectedCategory !== 'all' || hasNoBundles)
  // Without the categories, which could not be read, the services are in one list
  const sections = selectedCategory === 'all'
    ? apiCategories.map(({ slug, name }) => ({ slug, name, services: shown.filter(({ category }) => category === slug) })).filter(({ services }) => services.length > 0)
    : []

  return (
    <>
      <SEO
        title="WoW Boosting Services | Mythic+, Raids, PvP"
        description="World of Warcraft boosting services for Midnight, paid with in-game gold: Mythic+, raids by the seat, PvP, leveling, achievements, and bundles."
        keywords="WoW boosting services, Mythic+ boost, raid runs, PvP boost, leveling, achievements, WoW bundles, WoW Midnight"
      />
      <div className="py-8 sm:py-12">
        <div className="container mx-auto px-4">
        {/* Header with Back Button */}
        <div className="mb-6">
          {games.length > 1 && <div className="mb-4"><BackLink to={ROUTES.services}>Games</BackLink></div>}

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
            <h1 className="text-3xl sm:text-4xl font-bold mb-3">Our Services</h1>
            <p className="text-gray-400 max-w-2xl mx-auto text-balance">Choose a boost, and pay for it with in-game gold.</p>
          </div>
        </div>

        {/* Search & Filters: they are of the services, and do nothing to a bundle or to a request */}
        {showsServices && <ServicesFilters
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
          priceMin={priceMin}
          priceMax={priceMax}
          activeFilterCount={activeFilterCount}
          onClearFilter={clearFilter}
          onClearAllFilters={clearAllFilters}
          formatGold={formatGold}
        />}

        {/* Category Tabs & Region */}
        <ServicesCategoryNav
          categories={tabs}
          selectedCategory={selectedCategory}
          onCategorySelect={setSelectedCategory}
          selectedRegion={selectedRegion}
          onRegionChange={setSelectedRegion}
        />

        {/* Tab content panel */}
        <div role="tabpanel" id="services-tabpanel" aria-labelledby={`tab-${selectedCategory}`}>

        {showsBundles && bundles.length > 0 && (
          <div className={selectedCategory === 'all' ? 'mb-8' : ''}>
            {selectedCategory === 'all' && <SectionTitle category="bundles">Bundles</SectionTitle>}
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4 sm:gap-6">
              {bundles.map((bundle) => (
                <BundleCard
                  key={bundle.id}
                  bundle={bundle}
                  loyaltyDiscount={loyaltyDiscount}
                  loyaltyTierDisplay={loyaltyTierDisplay}
                  loyaltyTierColor={loyaltyTierColor}
                />
              ))}
            </div>
          </div>
        )}
        {showsBundles && bundlesQuery.isLoadingError && <div className="mb-8"><FailedQuery query={bundlesQuery} what="the bundles" /></div>}
        {selectedCategory === 'bundles' && hasNoBundles && (
          <EmptyState variant="generic" title={`No Bundles in ${here} Yet`} description="Choose another region." />
        )}

        {/* Custom Order Section */}
        {selectedCategory === 'custom_order' && (
          <CustomOrderForm region={saidRegion} onRegionChange={setSelectedRegion} />
        )}

        {selectedCategory === 'RAID' && <AboutRaids />}
        {showsServices && servicesQuery.isLoadingError && <FailedQuery query={servicesQuery} what="the services" />}
        {sections.map((cat) => (
          <section key={cat.slug} className="mb-8" aria-label={`${cat.name} services`}>
            <SectionTitle category={cat.slug} count={cat.services.length}>{cat.name}</SectionTitle>
            {cat.slug === 'RAID' && <AboutRaids />}
            <div className={GRID}>{cat.services.map(card)}</div>
          </section>
        ))}
        {sections.length === 0 && shown.length > 0 && <div className={GRID}>{shown.map(card)}</div>}

        {((showsServices && servicesQuery.isLoading) || (showsBundles && isReadingBundles)) && (
          <div className={`${GRID} mt-6`}>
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

        {hasNoServices && (isFiltered ? (
          <EmptyState variant="generic" title="No Services Match Your Filters" action={{ label: 'Clear Filters', onClick: clearAllFilters }} />
        ) : (
          <EmptyState
            variant="generic"
            title={`No ${selectedCategory === 'all' ? 'Services' : selectedCategory === 'RAID' ? 'Raids' : `${categoryName(selectedCategory)} Services`} in ${here} Yet`}
            description="Choose another region."
          />
        ))}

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
          saidRegion={saidRegion}
          isOpen={isOrderModalOpen}
          onClose={() => setIsOrderModalOpen(false)}
        />
      )}
      </div>
    </>
  )
}

/** The name of a kind of service over its cards, with how many there are. */
function SectionTitle({ category, count, children }: { category: string; count?: number; children: string }) {
  const Icon = categoryIcon(category)
  return (
    <h2 className="text-lg sm:text-xl font-bold mb-4 flex items-center gap-2">
      <Icon className="w-5 h-5 shrink-0 text-wow-gold" aria-hidden="true" />
      {children}
      {/* In the letter of the text: in the one of a title a 1 reads as an I */}
      {count !== undefined && <span className="font-body text-sm font-normal text-gray-400 bg-wow-accent px-2 py-0.5 rounded-full">{count}</span>}
    </h2>
  )
}

export default Services
