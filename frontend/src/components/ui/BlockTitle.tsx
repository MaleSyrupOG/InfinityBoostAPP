/** The name of a part of a page. `days`: the ones that its numbers count. */
export default function BlockTitle({ children, days, id }: { children: string; days?: string; id?: string }) {
  return (
    <div className="flex flex-wrap items-baseline justify-between gap-x-3 mb-4">
      <h2 id={id} className="text-lg sm:text-xl font-bold">{children}</h2>
      {days && <span className="text-xs text-gray-400">{days}</span>}
    </div>
  )
}
