import { type ReactNode, useState, useEffect, useMemo, useCallback, useRef } from 'react'
import {
  ChevronUp,
  ChevronDown,
  ChevronsUpDown,
  Search,
  Download,
  FileX,
  ChevronLeft,
  ChevronRight,
} from 'lucide-react'
import { FailedQuery, type Loading } from '../../ui/QueryError'
import RowCard from '../../ui/RowCard'
import { useIsPhone } from '../../../hooks/useIsPhone'
import { counted } from '../../../utils/format'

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
}

type SortDirection = 'asc' | 'desc'

const PAGE_SIZE_OPTIONS = [25, 50, 100] as const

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
}: DataTableProps<T>) {
  const [sortColumn, setSortColumn] = useState<string | null>(null)
  const [sortDirection, setSortDirection] = useState<SortDirection>('asc')
  const [searchInput, setSearchInput] = useState('')
  const [debouncedSearch, setDebouncedSearch] = useState('')
  const [currentPage, setCurrentPage] = useState(1)
  const [pageSizeState, setPageSizeState] = useState<number>(pageSize)
  const downloadLinkRef = useRef<HTMLAnchorElement | null>(null)
  const isPhone = useIsPhone()
  const columns = useMemo(() => allOfThem.filter(({ onlyOnCard }) => !onlyOnCard), [allOfThem])

  // Debounce search input by 300ms
  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedSearch(searchInput)
    }, 300)
    return () => clearTimeout(timer)
  }, [searchInput])

  // Reset to page 1 when search or sort changes
  useEffect(() => {
    setCurrentPage(1)
  }, [debouncedSearch, sortColumn, sortDirection])

  const handleSortToggle = useCallback((columnKey: string) => {
    setSortColumn((prevCol) => {
      if (prevCol !== columnKey) {
        setSortDirection('asc')
        return columnKey
      }
      setSortDirection((prevDir) => {
        if (prevDir === 'asc') return 'desc'
        // desc -> clear sort
        setSortColumn(null)
        return 'asc'
      })
      return prevCol
    })
  }, [])

  // Filter rows by search
  const filteredData = useMemo(() => {
    if (!debouncedSearch || !searchKeys || searchKeys.length === 0) {
      return data
    }
    const query = debouncedSearch.toLowerCase()
    return data.filter((row) =>
      searchKeys.some((key) => {
        const value = row[key]
        return String(value ?? '').toLowerCase().includes(query)
      })
    )
  }, [data, debouncedSearch, searchKeys])

  // Sort filtered data
  const sortedData = useMemo(() => {
    if (!sortColumn) return filteredData

    return [...filteredData].sort((a, b) => {
      const aVal = getNestedValue(a, sortColumn)
      const bVal = getNestedValue(b, sortColumn)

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

      return sortDirection === 'asc' ? comparison : -comparison
    })
  }, [filteredData, sortColumn, sortDirection])

  // Paginate
  const totalPages = Math.max(1, Math.ceil(sortedData.length / pageSizeState))
  const safePage = Math.min(currentPage, totalPages)
  const startIndex = (safePage - 1) * pageSizeState
  const endIndex = Math.min(startIndex + pageSizeState, sortedData.length)
  const paginatedData = sortedData.slice(startIndex, endIndex)

  // Generate page numbers for pagination
  const pageNumbers = useMemo(() => {
    const pages: number[] = []
    const maxVisible = 5
    let start = Math.max(1, safePage - Math.floor(maxVisible / 2))
    const end = Math.min(totalPages, start + maxVisible - 1)
    start = Math.max(1, end - maxVisible + 1)
    for (let i = start; i <= end; i++) {
      pages.push(i)
    }
    return pages
  }, [safePage, totalPages])

  const handleExportCsv = useCallback(() => {
    if (!exportFilename) return

    const headerRow = columns
      .map((col) => escapeCsvValue(col.header))
      .join(',')

    const dataRows = sortedData.map((row) =>
      columns
        .map((col) => {
          const value = col.csvValue
            ? col.csvValue(row)
            : String(getNestedValue(row, col.key) ?? '')
          return escapeCsvValue(value)
        })
        .join(',')
    )

    const csvContent = [headerRow, ...dataRows].join('\r\n')
    const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' })
    const url = URL.createObjectURL(blob)

    const link = downloadLinkRef.current || document.createElement('a')
    downloadLinkRef.current = link
    link.href = url
    link.download = `${exportFilename}.csv`
    link.style.display = 'none'
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
    URL.revokeObjectURL(url)
  }, [exportFilename, sortedData, columns])

  const handlePageSizeChange = useCallback((newSize: number) => {
    setPageSizeState(newSize)
    setCurrentPage(1)
  }, [])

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
                value={sortColumn ? `${sortDirection} ${sortColumn}` : ''}
                onChange={(e) => {
                  const [direction, column] = e.target.value.split(' ')
                  setSortColumn(column ?? null)
                  setSortDirection(direction === 'desc' ? 'desc' : 'asc')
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
              value={pageSizeState}
              onChange={(e) => handlePageSizeChange(Number(e.target.value))}
              className="select text-sm max-md:w-auto max-md:shrink-0 max-md:px-2"
            >
              {PAGE_SIZE_OPTIONS.map((opt) => (
                <option key={opt} value={opt}>
                  {opt} / page
                </option>
              ))}
            </select>

            {exportFilename && (
              <button
                type="button"
                onClick={handleExportCsv}
                className="whitespace-nowrap text-xs bg-green-600 hover:bg-green-700 px-3 py-1.5 rounded flex items-center gap-1.5 text-white transition-colors"
              >
                <Download size={14} />
                Export CSV
              </button>
            )}
          </div>
        </div>
      )}

      {/* Table */}
      {isPhone && paginatedData.length > 0 && cards}
      {!isPhone && <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-gray-700">
              {allColumns.map((col) => {
                const isSortable = col.sortable === true
                const isSorted = sortColumn === col.key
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
                          {isSorted && sortDirection === 'asc' && (
                            <ChevronUp size={14} className="text-white" />
                          )}
                          {isSorted && sortDirection === 'desc' && (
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

      {/* Bottom pagination */}
      {sortedData.length > 0 && (
        <div className="flex flex-col sm:flex-row items-center justify-between gap-3 mt-4">
          <div className="text-sm text-gray-400">
            Showing {startIndex + 1}-{endIndex} of {counted(sortedData.length, 'result')}
          </div>
          <div className="flex items-center gap-1">
            <button
              type="button"
              onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
              disabled={safePage <= 1}
              className="px-2 py-1 rounded text-sm text-gray-400 hover:text-white hover:bg-wow-accent/30 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
              aria-label="Previous page"
            >
              <ChevronLeft size={16} />
            </button>
            {pageNumbers.map((num) => (
              <button
                key={num}
                type="button"
                onClick={() => setCurrentPage(num)}
                className={`px-3 py-1 rounded text-sm transition-colors ${
                  num === safePage
                    ? 'bg-wow-accent/50 text-white'
                    : 'text-gray-400 hover:text-white hover:bg-wow-accent/30'
                }`}
              >
                {num}
              </button>
            ))}
            <button
              type="button"
              onClick={() => setCurrentPage((p) => Math.min(totalPages, p + 1))}
              disabled={safePage >= totalPages}
              className="px-2 py-1 rounded text-sm text-gray-400 hover:text-white hover:bg-wow-accent/30 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
              aria-label="Next page"
            >
              <ChevronRight size={16} />
            </button>
          </div>
        </div>
      )}
    </div>
  )
}
