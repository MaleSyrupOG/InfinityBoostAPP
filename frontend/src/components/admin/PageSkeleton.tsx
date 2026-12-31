/** Not all of them as wide, as the rows of a table are. */
const ROWS = [
  'bg-wow-accent/50', 'bg-wow-accent/40 w-[98%]', 'bg-wow-accent/50', 'bg-wow-accent/40 w-[95%]',
  'bg-wow-accent/50 w-[97%]', 'bg-wow-accent/40', 'bg-wow-accent/50 w-[96%]', 'bg-wow-accent/40 w-[98%]',
]

/** A page with a table, while it comes. */
function PageSkeleton({ rows = ROWS.length }: { rows?: number }) {
  return (
    <div className="space-y-4">
      {/* Filter bar skeleton */}
      <div className="flex items-center gap-3">
        <div className="h-10 w-64 bg-wow-accent animate-pulse rounded" />
        <div className="h-10 w-32 bg-wow-accent animate-pulse rounded" />
      </div>

      {/* Table rows skeleton */}
      <div className="space-y-2">
        {/* Header row */}
        <div className="h-12 bg-wow-accent/70 animate-pulse rounded" />
        {ROWS.slice(0, rows).map((look, index) => <div key={index} className={`h-12 animate-pulse rounded ${look}`} />)}
      </div>
    </div>
  )
}

export default PageSkeleton
