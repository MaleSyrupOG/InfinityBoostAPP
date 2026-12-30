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
import RowCard from '../../ui/RowCard'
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
  /** Only on the card that a row is on a phone, neither in the table nor in its file. */
  onlyOnCard?: boolean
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
  emptyMessage?: string
  emptyDescription?: string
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

/** A sheet works out what starts like a formula, and people choose their names: those are written as text. A number stays a number. */
const LOOKS_LIKE_A_FORMULA = /^\s*[=+\-@]\s*\S/

function escapeCsvValue(value: string): string {
  if (LOOKS_LIKE_A_FORMULA.test(value) && !/^[+-]?[\d.,]+%?$/.test(value)) value = `'${value}`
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

/** A list with a search, an order, pages and a file. On a phone each row is a card: the first column is its title, the state goes next to
 *  it and the rest are lines with the name of their column. */
export function DataTable<T extends { id: string }>({
  columns: allOfThem,
  data,
  isLoading = false,
  from,
  searchPlaceholder = 'Search...',
  searchKeys,
  onRowClick,
  emptyMessage = 'No results found',
  emptyDescription = 'Try adjusting your search or filters',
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
  const columns = useMemo(() => allOfThem.filter(({ onlyOnCard }) => !onlyOnCard), [allOfThem])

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
      addToast({ type: 'error', title: 'The file was not made', message: apiReason(error, 'Not all of the list could be read. Try again.') })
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
                  className="text-left text-gray-400 py-3 px-4 font-medium text-xs uppercase tracking-wider"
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
                  <td key={col.key} className="py-3 px-4">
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

  const hasSearchEnabled = searchKeys && searchKeys.length > 0
  const showControls = hasSearchEnabled || exportFilename

  const nothing = (
    <div className="py-16 flex flex-col items-center justify-center text-center">
      <FileX size={48} className="text-gray-500 mb-3" />
      <p className="text-gray-400 font-bold text-sm">{emptyMessage}</p>
      <p className="text-gray-500 text-xs mt-1">{emptyDescription}</p>
    </div>
  )

  const [title, ...others] = allOfThem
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
              {/* The keyboard has something to press, and it is seen that there is more */}
              {onRowClick && (
                <button type="button" aria-label="Details" onClick={() => onRowClick(row)} className="-m-1 p-1 rounded text-gray-400 hover:text-white">
                  <ChevronRight size={18} />
                </button>
              )}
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
        <div className="flex flex-col md:flex-row items-start md:items-center justify-between gap-3 mb-4">
          {/* Left: Search */}
          {hasSearchEnabled ? (
            <div className="relative w-full md:w-72">
              <Search
                size={16}
                className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-400 pointer-events-none"
              />
              <input
                type="text"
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

          {/* Right: Page size + Export */}
          <div className="flex items-center gap-2 md:gap-3 max-md:w-full">
            {/* The titles of the columns do it in the table */}
            {isPhone && columns.some(({ sortable }) => sortable) && (
              <select
                aria-label="Sort by"
                value={current.sort ? `${current.direction} ${current.sort}` : ''}
                onChange={(e) => {
                  const [direction, column] = e.target.value.split(' ')
                  change({ sort: column ?? '', direction: direction === 'desc' ? 'desc' : 'asc' })
                }}
                className="select text-sm px-2"
              >
                <option value="">Sort by…</option>
                {columns.filter(({ sortable }) => sortable).flatMap(({ key, header }) => [
                  <option key={`asc ${key}`} value={`asc ${key}`}>{header} ↑</option>,
                  <option key={`desc ${key}`} value={`desc ${key}`}>{header} ↓</option>,
                ])}
              </select>
            )}
            <select
              value={current.size}
              onChange={(e) => change({ size: Number(e.target.value) })}
              className="select text-sm max-md:w-auto max-md:shrink-0 max-md:px-2"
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
                className="whitespace-nowrap text-xs bg-green-600 hover:bg-green-700 px-3 py-1.5 rounded flex items-center gap-1.5 text-white transition-colors disabled:opacity-50"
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
                const isSortable = col.sortable === true
                const isSorted = current.sort === col.key
                return (
                  <th
                    key={col.key}
                    className={`text-left text-gray-400 py-3 px-4 font-medium text-xs uppercase tracking-wider${
                      isSortable ? ' cursor-pointer hover:text-gray-200 select-none' : ''
                    }`}
                    style={col.width ? { width: col.width } : undefined}
                    onClick={isSortable ? () => handleSortToggle(col.key) : undefined}
                  >
                    <span className="inline-flex items-center gap-1">
                      {col.header}
                      {isSortable && (
                        <>
                          {isSorted && current.direction === 'asc' && (
                            <ChevronUp size={14} className="text-white" />
                          )}
                          {isSorted && current.direction === 'desc' && (
                            <ChevronDown size={14} className="text-white" />
                          )}
                          {!isSorted && (
                            <ChevronsUpDown size={14} className="text-gray-500" />
                          )}
                        </>
                      )}
                    </span>
                  </th>
                )
              })}
            </tr>
          </thead>
          <tbody>
            {paginatedData.map((row) => (
              <tr
                key={row.id}
                className={`border-b border-gray-800 hover:bg-wow-accent/30 transition-colors${
                  onRowClick ? ' cursor-pointer' : ''
                }`}
                onClick={onRowClick ? () => onRowClick(row) : undefined}
              >
                {columns.map((col) => (
                  <td key={col.key} className="py-3 px-4 text-gray-300">{show(row, col)}</td>
                ))}
                {actions && (
                  <td
                    className="py-3 px-4 text-gray-300"
                    onClick={(e) => e.stopPropagation()}
                  >
                    {actions(row)}
                  </td>
                )}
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
