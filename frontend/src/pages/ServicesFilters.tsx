import { useRef } from 'react'
import { Search, X } from 'lucide-react'

interface TabDef {
  id: string
  name: string
  icon: string
  service_count?: number
}

interface ServicesFiltersProps {
  searchInput: string
  onSearchInputChange: (value: string) => void
  onSearchSubmit: () => void
  onClearSearch: () => void
  showPriceFilter: boolean
  onTogglePriceFilter: () => void
  priceMinInput: string
  onPriceMinChange: (value: string) => void
  priceMaxInput: string
  onPriceMaxChange: (value: string) => void
  onApplyPriceFilter: () => void
  // Active filter state
  search: string
  selectedCategory: string
  categories: TabDef[]
  priceMin: number | undefined
  priceMax: number | undefined
  activeFilterCount: number
  onClearFilter: (key: string) => void
  onClearAllFilters: () => void
  formatGold: (amount: number) => string
}

export default function ServicesFilters({
  searchInput,
  onSearchInputChange,
  onSearchSubmit,
  onClearSearch,
  showPriceFilter,
  onTogglePriceFilter,
  priceMinInput,
  onPriceMinChange,
  priceMaxInput,
  onPriceMaxChange,
  onApplyPriceFilter,
  search,
  selectedCategory,
  categories,
  priceMin,
  priceMax,
  activeFilterCount,
  onClearFilter,
  onClearAllFilters,
  formatGold,
}: ServicesFiltersProps) {
  const searchInputRef = useRef<HTMLInputElement>(null)

  return (
    <div className="mb-6">
      {/* Search Input */}
      <div className="relative mb-4">
        <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-5 h-5 text-gray-400 pointer-events-none" aria-hidden="true" />
        <input
          ref={searchInputRef}
          type="text"
          value={searchInput}
          onChange={(e) => onSearchInputChange(e.target.value)}
          maxLength={100}
          onKeyDown={(e) => {
            if (e.key === 'Enter') onSearchSubmit()
          }}
          placeholder="Search services..."
          className="input w-full pl-10 pr-10 min-h-[44px]"
          aria-label="Search services"
        />
        {searchInput && (
          <button
            onClick={() => {
              onClearSearch()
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
          onClick={onTogglePriceFilter}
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
              onChange={(e) => onPriceMinChange(e.target.value)}
              onBlur={onApplyPriceFilter}
              onKeyDown={(e) => { if (e.key === 'Enter') onApplyPriceFilter() }}
              placeholder="Min gold"
              className="input w-28 min-h-[44px] text-sm"
              min={0}
              aria-label="Minimum price in gold"
            />
            <span className="text-gray-400 text-sm">to</span>
            <input
              type="number"
              value={priceMaxInput}
              onChange={(e) => onPriceMaxChange(e.target.value)}
              onBlur={onApplyPriceFilter}
              onKeyDown={(e) => { if (e.key === 'Enter') onApplyPriceFilter() }}
              placeholder="Max gold"
              className="input w-28 min-h-[44px] text-sm"
              min={0}
              aria-label="Maximum price in gold"
            />
            <button
              onClick={onApplyPriceFilter}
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
              <button onClick={() => onClearFilter('search')} aria-label="Clear search filter" className="ml-1 hover:text-white transition-colors">
                <X className="w-3.5 h-3.5" />
              </button>
            </span>
          )}
          {selectedCategory !== 'all' && (
            <span className="inline-flex items-center gap-1 px-3 py-1 rounded-full bg-wow-gold/20 text-wow-gold text-sm">
              Category: {categories.find((c) => c.id === selectedCategory)?.name || selectedCategory}
              <button onClick={() => onClearFilter('category')} aria-label="Clear category filter" className="ml-1 hover:text-white transition-colors">
                <X className="w-3.5 h-3.5" />
              </button>
            </span>
          )}
          {(priceMin !== undefined || priceMax !== undefined) && (
            <span className="inline-flex items-center gap-1 px-3 py-1 rounded-full bg-wow-gold/20 text-wow-gold text-sm">
              {priceMin !== undefined && priceMax !== undefined
                ? `Price: ${formatGold(priceMin)} – ${formatGold(priceMax)}`
                : priceMin !== undefined
                  ? `Min: ${formatGold(priceMin)}`
                  : `Max: ${formatGold(priceMax!)}`}
              <button onClick={() => onClearFilter('price')} aria-label="Clear price filter" className="ml-1 hover:text-white transition-colors">
                <X className="w-3.5 h-3.5" />
              </button>
            </span>
          )}
          {activeFilterCount >= 2 && (
            <button
              onClick={onClearAllFilters}
              className="px-3 py-1 rounded-full text-sm text-gray-400 hover:text-white hover:bg-wow-accent/50 transition-colors"
            >
              Clear All
            </button>
          )}
        </div>
      )}
    </div>
  )
}

export type { TabDef }
