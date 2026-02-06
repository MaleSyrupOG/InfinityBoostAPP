function AdvertiserPageSkeleton() {
  return (
    <div className="space-y-4">
      {/* Filter bar skeleton */}
      <div className="flex items-center gap-3">
        <div className="h-10 w-64 bg-wow-accent animate-pulse rounded" />
        <div className="h-10 w-32 bg-wow-accent animate-pulse rounded" />
      </div>

      {/* Table skeleton */}
      <div className="space-y-2">
        <div className="h-12 bg-wow-accent/70 animate-pulse rounded" />
        <div className="h-12 bg-wow-accent/50 animate-pulse rounded" />
        <div className="h-12 bg-wow-accent/40 animate-pulse rounded w-[98%]" />
        <div className="h-12 bg-wow-accent/50 animate-pulse rounded" />
        <div className="h-12 bg-wow-accent/40 animate-pulse rounded w-[95%]" />
        <div className="h-12 bg-wow-accent/50 animate-pulse rounded w-[97%]" />
      </div>
    </div>
  )
}

export default AdvertiserPageSkeleton
