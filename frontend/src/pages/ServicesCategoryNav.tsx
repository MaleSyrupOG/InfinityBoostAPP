import RegionSelector from '../components/RegionSelector'
import type { Region } from '../types/region'
import { categoryIcon } from '../utils/categories'

export interface TabDef {
  id: string
  name: string
  service_count?: number
}

interface ServicesCategoryNavProps {
  categories: TabDef[]
  selectedCategory: string
  onCategorySelect: (category: string) => void
  selectedRegion: Region
  onRegionChange: (region: Region) => void
}

export default function ServicesCategoryNav({
  categories,
  selectedCategory,
  onCategorySelect,
  selectedRegion,
  onRegionChange,
}: ServicesCategoryNavProps) {
  return (
    <div className="flex flex-col lg:flex-row lg:items-start justify-between gap-4 mb-6 sm:mb-8">
      {/* In as many lines as they need: one that is out of the screen is not found */}
      <nav className="min-w-0" aria-label="Service categories">
        <div className="flex flex-wrap gap-2" role="tablist">
          {categories.map((cat) => {
            const Icon = categoryIcon(cat.id)
            return <button
              key={cat.id}
              id={`tab-${cat.id}`}
              role="tab"
              aria-selected={selectedCategory === cat.id}
              aria-controls="services-tabpanel"
              onClick={() => onCategorySelect(cat.id)}
              className={`inline-flex items-center px-3 sm:px-4 py-2.5 sm:py-2 min-h-[44px] rounded-lg transition-colors whitespace-nowrap text-sm sm:text-base ${
                selectedCategory === cat.id
                  ? 'bg-wow-gold text-black'
                  : 'bg-wow-card hover:bg-wow-accent'
              }`}
            >
              <Icon className="mr-1.5 sm:mr-2 w-4 h-4 shrink-0" aria-hidden="true" />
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
          })}
        </div>
      </nav>

      {/* The one of the prices. A request has none, and its form asks for the region */}
      {selectedCategory !== 'custom_order' && (
        <div className="flex items-center gap-2 shrink-0">
          <span className="text-sm sm:text-base text-gray-400">Region:</span>
          <RegionSelector value={selectedRegion} onChange={onRegionChange} size="sm" />
        </div>
      )}
    </div>
  )
}
