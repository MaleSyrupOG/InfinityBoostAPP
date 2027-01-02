import { ChevronLeft, ChevronRight } from 'lucide-react'
import type { ToPage } from '../../../hooks/useAsked'
import { counted } from '../../../utils/format'

interface PagesProps {
  /** How many rows there are in all the pages. */
  total: number
  page: number
  size: number
  onPage: (page: ToPage) => void
}

export const lastPage = (total: number, size: number) => Math.max(1, Math.ceil(total / size))

/** Under a list: which rows are these, of how many, and the way to the others. */
export function Pages({ total, page, size, onPage }: PagesProps) {
  const last = lastPage(total, size), current = Math.min(page, last)
  // There is nothing to press for another one
  if (last === 1) return <p className="mt-4 text-sm text-gray-400">{counted(total, 'result')}</p>
  const end = Math.min(last, Math.max(1, current - 2) + 4), start = Math.max(1, end - 4)
  // From the page that was asked for last, which may not be on the screen yet
  const step = (by: number) => onPage((asked) => Math.min(last, Math.max(1, Math.min(asked, last) + by)))
  const arrow = 'px-2 py-1 max-md:min-h-[44px] rounded text-sm text-gray-400 hover:text-white hover:bg-wow-accent/30 disabled:opacity-40 disabled:cursor-not-allowed transition-colors'

  return (
    <div className="flex flex-col sm:flex-row items-center justify-between gap-3 mt-4">
      <div className="text-sm text-gray-400">
        Showing {(current - 1) * size + 1}-{Math.min(current * size, total)} of {counted(total, 'result')}
      </div>
      <div className="flex items-center gap-1">
        <button type="button" onClick={() => step(-1)} disabled={current <= 1} className={arrow} aria-label="Previous page">
          <ChevronLeft size={16} />
        </button>
        {Array.from({ length: end - start + 1 }, (_, i) => start + i).map((num) => (
          <button
            key={num}
            type="button"
            onClick={() => onPage(num)}
            aria-current={num === current ? 'page' : undefined}
            className={`px-3 py-1 max-md:min-h-[44px] rounded text-sm transition-colors ${
              num === current
                ? 'bg-wow-accent/50 text-white'
                : 'text-gray-400 hover:text-white hover:bg-wow-accent/30'
            }`}
          >
            {num}
          </button>
        ))}
        <button type="button" onClick={() => step(1)} disabled={current >= last} className={arrow} aria-label="Next page">
          <ChevronRight size={16} />
        </button>
      </div>
    </div>
  )
}

/** Under a list that the API cuts and that has no pages: it does not stop without saying it. */
export function OnlySome({ shown, total = 0, isFirst = false }: { shown: number; total?: number; isFirst?: boolean }) {
  if (total <= shown) return null
  return (
    <p className="text-sm text-gray-400 text-center mt-3">
      {isFirst ? `These are ${shown} of ${total}, and the ones to settle go first.` : `These are the last ${shown} of ${total}.`} What you search for is only
      looked for in them.
    </p>
  )
}
