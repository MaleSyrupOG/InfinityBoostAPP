/** The title of a block of numbers, with the days that it counts. */
export default function BlockTitle({ children, days }: { children: string; days: string }) {
  return (
    <div className="flex flex-wrap items-baseline justify-between gap-x-3 mb-4">
      <h3 className="text-lg font-bold">{children}</h3>
      <span className="text-xs text-gray-400">{days}</span>
    </div>
  )
}
