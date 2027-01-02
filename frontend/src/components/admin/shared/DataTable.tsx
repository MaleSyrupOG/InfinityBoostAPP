import { type ReactNode, useState, useEffect, useMemo, useRef } from 'react'
import {
  ChevronUp,
  ChevronDown,
  ChevronsUpDown,
  Search,
  Download,
  FileX,
  ChevronRight,
} from 'lucide-react'
import { FailedQuery, type Loading } from '../../ui/QueryError'
import RowCard, { pressed } from '../../ui/RowCard'
import { PAGE_SIZES, pageFrom, type Asked, type AskedChange } from '../../../hooks/useAsked'
import { useIsPhone } from '../../../hooks/useIsPhone'
import { apiReason } from '../../../utils/apiError'
import { Pages, lastPage } from './Pages'
import { useToast } from './useToast'

export interface Column<T> {
  key: string
  header: string
  sortable?: boolean
  render?: (row: T) => ReactNode
  csvValue?: (row: T) => string
  width?: string
}

interface DataTableProps<T extends { id: string }> {
  columns: Column<T>[]
  data: T[]
  isLoading?: boolean
  /** Where the rows come from, and what they are as it reads after "We couldn't load": without rows because it failed is not empty. */
  from?: { query: Loading; what: string }
  searchPlaceholder?: string
  searchKeys?: (keyof T)[]
  onRowClick?: (row: T) => void
  /** Of a list that is really empty. A search or a filter that finds nothing says something else. */
  emptyMessage: string
  /** Only if it adds something to the line over it. */
  emptyDescription?: string
  /** A filter or a date of the page is on, and what takes them off. */
  isFiltered?: boolean
  onClear?: () => void
  exportFilename?: string
  actions?: (row: T) => ReactNode
  pageSize?: 25 | 50 | 100
  /** The API makes the pages: `data` is only the one that is asked for, and what is searched and put in order is all of them. */
  pages?: {
    asked: Asked
    ask: (change: AskedChange) => void
    /** How many there are in all the pages. */
    total: number
    /** The rows are the ones of before, while the ones that were asked for come. */
    isOld: boolean
    /** All of them, for the file. */
    every: () => Promise<T[]>
  }
}

/** A sheet works out what starts like a formula, and people choose their names: those are written as text. A number, or a line in its place, stays
 *  as it is. A cell also starts inside a value, after what a sheet can take for its separator: in half of Europe it is ';', and there our quotes
 *  do not count. */
const STARTS_A_FORMULA = /((?:^|[;\t\r\n])[\s"]*)(?=[=+\-@])/g
const IS_A_NUMBER = /^[+-]?[\d.,]*%?$/

function escapeCsvValue(value: string): string {
  if (!IS_A_NUMBER.test(value)) value = value.replace(STARTS_A_FORMULA, "$1'")
  if (value.includes(',') || value.includes('"') || value.includes('\n') || value.includes('\r')) {
    return `"${value.replace(/"/g, '""')}"`
  }
  return value
}

function getNestedValue<T>(row: T, key: string): unknown {
  return (row as Record<string, unknown>)[key]
}

function saveCsv<T>(name: string, columns: Column<T>[], rows: T[]) {
  const line = (values: string[]) => values.map(escapeCsvValue).join(',')
  const csvContent = [
    line(columns.map((col) => col.header)),
    ...rows.map((row) => line(columns.map((col) => (col.csvValue ? col.csvValue(row) : String(getNestedValue(row, col.key) ?? ''))))),
  ].join('\r\n')
  const url = URL.createObjectURL(new Blob([csvContent], { type: 'text/csv;charset=utf-8;' }))
  const link = document.createElement('a')
  link.href = url
  link.download = `${name}.csv`
  link.style.display = 'none'
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  URL.revokeObjectURL(url)
}

/** The room of a cell. Less on a tablet, where the menu takes a third of the screen: the first columns, with the state, fit in the rest. */
const CELL = 'py-3 px-4 max-lg:px-1.5'

/** Of a row and of its card. The keyboard has something to press, and it is seen that there is more. A finger has more room than what is drawn. */
export const DetailsButton = ({ onClick }: { onClick: () => void }) => (
  <button
    type="button" aria-label="Details" onClick={onClick}
    className="-m-1 p-1 max-md:-m-[13px] max-md:min-w-[44px] max-md:min-h-[44px] inline-flex items-center justify-center rounded text-gray-400 hover:text-white"
  >
    <ChevronRight size={18} />
  </button>
)

/** A list with a search, an order, pages and a file. On a phone each row is a card: the first column is its title, the state goes next to
 *  it and the rest are lines with the name of their column. */
export function DataTable<T extends { id: string }>({
  columns,
  data,
  isLoading = false,
  from,
  searchPlaceholder = 'Search...',
  searchKeys,
  onRowClick,
  emptyMessage,
  emptyDescription,
  isFiltered = false,
  onClear,
  exportFilename,
  actions,
  pageSize = 25,
  pages,
}: DataTableProps<T>) {
  const [own, setOwn] = useState<Asked>({ search: '', sort: '', direction: 'asc', page: 1, size: pageSize })
  const [searchInput, setSearchInput] = useState(pages?.asked.search ?? '')
  const [isExporting, setIsExporting] = useState(false)
  const { addToast } = useToast()
  const isPhone = useIsPhone()

  // In a list with pages, what is asked is in the address, and the API does it. In any other one, all of the rows are here.
  const current = pages?.asked ?? own
  const change = (what: AskedChange) => (pages ? pages.ask(what) : setOwn((before) => ({ ...before, ...what, page: pageFrom(what.page ?? 1, before.page) })))

  // A letter does not ask: whoever writes stops for a moment
  const askNow = pages?.ask
  const written = useRef(current.search)
  useEffect(() => {
    const text = askNow ? searchInput.trim() : searchInput
    if (text === written.current) return
    const timer = setTimeout(() => {
      written.current = text
      if (askNow) askNow({ search: text })
      else setOwn((before) => ({ ...before, search: text, page: 1 }))
    }, 300)
    return () => clearTimeout(timer)
  }, [searchInput, askNow])
  // The address can change without the box: the link of the menu opens the list without a search
  useEffect(() => {
    if (current.search === written.current) return
    written.current = current.search
    setSearchInput(current.search)
  }, [current.search])

  const handleSortToggle = (columnKey: string) => {
    if (current.sort !== columnKey) change({ sort: columnKey, direction: 'asc' })
    else if (current.direction === 'asc') change({ sort: columnKey, direction: 'desc' })
    else change({ sort: '', direction: 'asc' })
  }

  // Filter rows by search
  const filteredData = useMemo(() => {
    if (pages || !current.search || !searchKeys || searchKeys.length === 0) {
      return data
    }
    const query = current.search.toLowerCase()
    return data.filter((row) =>
      searchKeys.some((key) => {
        const value = row[key]
        return String(value ?? '').toLowerCase().includes(query)
      })
    )
  }, [data, pages, current.search, searchKeys])

  // Sort filtered data
  const sortedData = useMemo(() => {
    const { sort, direction } = current
    if (pages || !sort) return filteredData

    return [...filteredData].sort((a, b) => {
      const aVal = getNestedValue(a, sort)
      const bVal = getNestedValue(b, sort)

      let comparison: number
      if (typeof aVal === 'number' && typeof bVal === 'number') {
        comparison = aVal - bVal
      } else {
        comparison = String(aVal ?? '').localeCompare(String(bVal ?? ''))
      }

      // Tiebreaker on id to prevent unstable sort
      if (comparison === 0) {
        comparison = a.id.localeCompare(b.id)
      }

      return direction === 'asc' ? comparison : -comparison
    })
  }, [filteredData, pages, current])

  const count = pages ? pages.total : sortedData.length
  const last = lastPage(count, current.size), safePage = Math.min(current.page, last)
  const paginatedData = pages ? data : sortedData.slice((safePage - 1) * current.size, safePage * current.size)

  // The page of an address, or the one where somebody was, may not be there any more
  const isBeyond = !!askNow && !pages.isOld && !isLoading && count > 0 && current.page > last
  useEffect(() => {
    if (isBeyond) askNow?.({ page: last })
  }, [isBeyond, askNow, last])

  const handleExportCsv = async () => {
    if (!exportFilename) return
    setIsExporting(true)
    try {
      saveCsv(exportFilename, columns, pages ? await pages.every() : sortedData)
    } catch (error) {
      // Not even with the rows that came: it would look whole
      addToast({ type: 'error', title: 'Failed to export the list', message: apiReason(error, 'Not all of the list could be read. Try again.') })
    } finally {
      setIsExporting(false)
    }
  }

  // Compute columns including actions column
  const allColumns = useMemo(() => {
    if (!actions) return columns
    return [
      ...columns,
      {
        key: '__actions__',
        header: 'Actions',
        sortable: false,
      } as Column<T>,
    ]
  }, [columns, actions])

  // Skeleton row widths for visual variety
  const skeletonWidths = [100, 95, 98, 92, 97, 90, 96, 93]

  if (from?.query.isLoadingError) return <FailedQuery {...from} />

  const show = (row: T, col: Column<T>): ReactNode => (col.render ? col.render(row) : String(getNestedValue(row, col.key) ?? ''))

  if (isLoading && isPhone) {
    return (
      <div className="space-y-3" aria-hidden="true">
        {skeletonWidths.slice(0, 4).map((width) => <div key={width} className="h-40 bg-wow-accent/50 animate-pulse rounded-lg" />)}
      </div>
    )
  }

  if (isLoading) {
    return (
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-gray-700">
              {allColumns.map((col) => (
                <th
                  key={col.key}
                  className={`text-left text-gray-400 ${CELL} font-medium text-xs uppercase tracking-wider`}
                  style={col.width ? { width: col.width } : undefined}
                >
                  {col.header}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {skeletonWidths.map((width, rowIndex) => (
              <tr key={rowIndex} className="border-b border-gray-800">
                {allColumns.map((col) => (
                  <td key={col.key} className={CELL}>
                    <div
                      className="h-4 bg-wow-accent/50 animate-pulse rounded"
                      style={{ width: `${width}%` }}
                    />
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    )
  }

  // While other rows come, the ones that are missing are the ones of the search of before
  const isNarrowed = isFiltered || !!current.search || !!pages?.isOld
  const hasSearchEnabled = searchKeys && searchKeys.length > 0
  // There is nothing to search nor to put in order in a list that is empty by itself
  const isEmpty = count === 0 && !isNarrowed
  const showControls = (hasSearchEnabled || exportFilename) && !isEmpty

  const clear = () => {
    written.current = ''
    setSearchInput('')
    change({ search: '' })
    onClear?.()
  }
  const nothing = (
    <div className="py-16 flex flex-col items-center justify-center text-center">
      <FileX size={48} className="text-gray-500 mb-3" />
      <p className="text-gray-400 font-bold text-sm">{isNarrowed ? 'No results match your filters' : emptyMessage}</p>
      {!isNarrowed && emptyDescription && <p className="text-gray-400 text-xs mt-1">{emptyDescription}</p>}
      {isNarrowed && (onClear || current.search) && <button type="button" onClick={clear} className="btn-secondary text-sm mt-3">Clear Filters</button>}
    </div>
  )

  const [title, ...others] = columns
  const state = others.find(({ header }) => header === 'Status')
  const cards = (
    <ul className="space-y-3">
      {paginatedData.map((row) => (
        <RowCard
          key={row.id}
          title={show(row, title)}
          corner={(state || onRowClick) && (
            <>
              {state && <div className="text-right [&_.flex-col]:items-end">{show(row, state)}</div>}
              {onRowClick && <DetailsButton onClick={() => onRowClick(row)} />}
            </>
          )}
          lines={others.filter((col) => col !== state).map((col) => ({ name: col.header, value: show(row, col) }))}
          onOpen={onRowClick && (() => onRowClick(row))}
        >
          {actions?.(row)}
        </RowCard>
      ))}
    </ul>
  )

  return (
    <div>
      {/* Top controls */}
      {showControls && (
        <div className="flex flex-col md:flex-row md:flex-wrap items-start md:items-center justify-between gap-3 mb-4">
          {/* Left: Search */}
          {hasSearchEnabled ? (
            // On a tablet the size and the file can go under it, and then it has the whole line
            <div className="relative w-full md:w-auto md:flex-1 md:min-w-72 lg:flex-none lg:w-72">
              <Search
                size={16}
                className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-400 pointer-events-none"
              />
              <input
                type="text"
                aria-label="Search"
                value={searchInput}
                onChange={(e) => setSearchInput(e.target.value)}
                maxLength={100}
                placeholder={searchPlaceholder}
                className="input pl-9 w-full text-sm"
              />
            </div>
          ) : (
            <div />
          )}

          {/* Right: Page size + Export. On a phone the order goes first, on its own line */}
          <div className="flex max-md:flex-wrap items-center justify-between gap-2 md:gap-3 max-md:w-full md:ml-auto">
            {/* The titles of the columns do it in the table */}
            {isPhone && columns.some(({ sortable }) => sortable) && (
              <select
                aria-label="Sort by"
                value={current.sort ? `${current.direction} ${current.sort}` : ''}
                onChange={(e) => {
                  const [direction, column] = e.target.value.split(' ')
                  change({ sort: column ?? '', direction: direction === 'desc' ? 'desc' : 'asc' })
                }}
                className="select text-sm min-h-[44px]"
              >
                <option value="">Sort by...</option>
                {columns.filter(({ sortable }) => sortable).flatMap(({ key, header }) => [
                  <option key={`asc ${key}`} value={`asc ${key}`}>{header} ↑</option>,
                  <option key={`desc ${key}`} value={`desc ${key}`}>{header} ↓</option>,
                ])}
              </select>
            )}
            <select
              aria-label="Rows per page"
              value={current.size}
              onChange={(e) => change({ size: Number(e.target.value) })}
              className="select text-sm w-auto shrink-0 max-md:min-h-[44px]"
            >
              {PAGE_SIZES.map((opt) => (
                <option key={opt} value={opt}>
                  {opt} / page
                </option>
              ))}
            </select>

            {exportFilename && (
              <button
                type="button"
                onClick={handleExportCsv}
                disabled={isExporting}
                className="btn-secondary text-sm whitespace-nowrap inline-flex items-center gap-1.5"
              >
                <Download size={14} />
                {isExporting ? 'Exporting...' : 'Export CSV'}
              </button>
            )}
          </div>
        </div>
      )}

      {/* Table */}
      <div aria-busy={pages?.isOld} className={pages?.isOld ? 'opacity-60 transition-opacity' : undefined}>
      {isPhone && paginatedData.length > 0 && cards}
      {!isPhone && <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-gray-700">
              {allColumns.map((col) => {
                const isSortable = col.sortable === true && !isEmpty
                const isSorted = current.sort === col.key
                const Icon = !isSorted ? ChevronsUpDown : current.direction === 'asc' ? ChevronUp : ChevronDown
                return (
                  <th
                    key={col.key}
                    aria-sort={!isSortable ? undefined : !isSorted ? 'none' : current.direction === 'asc' ? 'ascending' : 'descending'}
                    className={`text-left text-gray-400 font-medium text-xs uppercase tracking-wider${isSortable ? '' : ` ${CELL}`}`}
                    style={col.width ? { width: col.width } : undefined}
                  >
                    {isSortable ? (
                      <button
                        type="button" onClick={() => handleSortToggle(col.key)}
                        className={`w-full ${CELL} flex items-center gap-1 text-left uppercase hover:text-gray-200`}
                      >
                        {col.header}
                        <Icon size={14} className={`shrink-0 ${isSorted ? 'text-white' : 'text-gray-500'}`} />
                      </button>
                    ) : col.header}
                  </th>
                )
              })}
              {onRowClick && <th className="relative"><span className="sr-only">Details</span></th>}
            </tr>
          </thead>
          <tbody>
            {paginatedData.map((row) => (
              <tr
                key={row.id}
                className={`border-b border-gray-800 hover:bg-wow-accent/30 transition-colors${
                  onRowClick ? ' cursor-pointer' : ''
                }`}
                onClick={onRowClick && pressed(() => onRowClick(row))}
              >
                {columns.map((col) => (
                  <td key={col.key} className={`${CELL} text-gray-300`}>{show(row, col)}</td>
                ))}
                {actions && (
                  <td
                    className={`${CELL} text-gray-300`}
                    onClick={(e) => e.stopPropagation()}
                  >
                    {actions(row)}
                  </td>
                )}
                {onRowClick && <td className={`${CELL} text-right`}><DetailsButton onClick={() => onRowClick(row)} /></td>}
              </tr>
            ))}
          </tbody>
        </table>
      </div>}
      {/* Out of the table, which can be wider than the screen */}
      {paginatedData.length === 0 && nothing}
      </div>

      {count > 0 && <Pages total={count} page={current.page} size={current.size} onPage={(page) => change({ page })} />}
    </div>
  )
}
