/** Cards beside each other. From md on the menu of the panel is beside the page, so there is room for one less than the screen says. */
export const CARD_GRID = 'grid grid-cols-1 sm:grid-cols-2 md:grid-cols-1 lg:grid-cols-2 xl:grid-cols-3 gap-4'

/** The cards of the catalog while they come. */
export default function CardGridSkeleton({ count }: { count: number }) {
  return (
    <div className={CARD_GRID}>
      {[...Array(count)].map((_, i) => (
        <div key={i} className="bg-wow-accent rounded-lg p-4 animate-pulse">
          <div className="w-full h-32 bg-wow-accent/50 rounded mb-3" />
          <div className="flex items-start justify-between mb-2">
            <div className="flex-1">
              <div className="h-5 w-32 bg-wow-accent/50 rounded mb-1" />
              <div className="h-3 w-20 bg-wow-accent/30 rounded mb-1" />
              <div className="h-4 w-24 bg-wow-accent/40 rounded" />
            </div>
            <div className="h-5 w-14 bg-wow-accent/40 rounded" />
          </div>
          <div className="flex gap-2 mt-3">
            <div className="flex-1 h-6 bg-wow-accent/30 rounded" />
            <div className="flex-1 h-6 bg-wow-accent/30 rounded" />
            <div className="h-6 w-14 bg-wow-accent/30 rounded" />
          </div>
        </div>
      ))}
    </div>
  )
}
