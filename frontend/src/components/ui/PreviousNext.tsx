import type { ReactNode } from 'react'
import { counted } from '../../utils/format'

interface PreviousNextProps {
  page: number
  size: number
  /** How many there are in all the pages, and what one of them is called. */
  total: number
  what: string
  onPage: (page: number) => void
  /** At the other side: how many there are in each page, if somebody can choose it. */
  children?: ReactNode
}

const BUTTON = 'text-sm px-3 py-1 max-md:min-h-[44px] rounded bg-gray-700 hover:bg-gray-600 disabled:opacity-40 disabled:cursor-not-allowed'

/** Under a list whose pages the API makes. There is nothing to say of one page. */
export default function PreviousNext({ page, size, total, what, onPage, children }: PreviousNextProps) {
  const last = Math.max(1, Math.ceil(total / size))
  if (last === 1 && !children) return null
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 mt-4 pt-4 border-t border-gray-800">
      {children}
      {last > 1 && (
        <div className="flex items-center gap-3 ml-auto">
          <button type="button" onClick={() => onPage(page - 1)} disabled={page <= 1} className={BUTTON}>Previous</button>
          <span className="text-sm text-gray-400">Page {page} of {last}, {counted(total, what)}</span>
          <button type="button" onClick={() => onPage(page + 1)} disabled={page >= last} className={BUTTON}>Next</button>
        </div>
      )}
    </div>
  )
}
