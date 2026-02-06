function BoosterPageSkeleton() {
  return (
    <div className="space-y-4">
      {/* Header skeleton */}
      <div className="flex items-center gap-3">
        <div className="h-10 w-64 bg-wow-accent animate-pulse rounded" />
        <div className="h-10 w-32 bg-wow-accent animate-pulse rounded" />
      </div>

      {/* Two-column grid skeleton */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="space-y-3">
          <div className="h-24 bg-wow-accent/50 animate-pulse rounded" />
          <div className="h-24 bg-wow-accent/40 animate-pulse rounded" />
          <div className="h-24 bg-wow-accent/50 animate-pulse rounded" />
        </div>
        <div className="lg:col-span-2 space-y-3">
          <div className="h-48 bg-wow-accent/50 animate-pulse rounded" />
          <div className="h-32 bg-wow-accent/40 animate-pulse rounded" />
        </div>
      </div>
    </div>
  )
}

export default BoosterPageSkeleton
