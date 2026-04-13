import RegionSelector from '../components/RegionSelector'
import type { Region } from '../types/region'

interface TabDef {
  id: string
  name: string
  icon: string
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
              onClick={() => onCategorySelect(cat.id)}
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
        <RegionSelector value={selectedRegion} onChange={onRegionChange} size="sm" />
      </div>
    </div>
  )
}
