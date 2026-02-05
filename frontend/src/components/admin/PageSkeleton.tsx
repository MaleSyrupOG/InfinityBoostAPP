function PageSkeleton() {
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

        {/* Data rows with varying widths */}
        <div className="h-12 bg-wow-accent/50 animate-pulse rounded" />
        <div className="h-12 bg-wow-accent/40 animate-pulse rounded w-[98%]" />
        <div className="h-12 bg-wow-accent/50 animate-pulse rounded" />
        <div className="h-12 bg-wow-accent/40 animate-pulse rounded w-[95%]" />
        <div className="h-12 bg-wow-accent/50 animate-pulse rounded w-[97%]" />
        <div className="h-12 bg-wow-accent/40 animate-pulse rounded" />
        <div className="h-12 bg-wow-accent/50 animate-pulse rounded w-[96%]" />
        <div className="h-12 bg-wow-accent/40 animate-pulse rounded w-[98%]" />
      </div>
    </div>
  )
}

export default PageSkeleton
