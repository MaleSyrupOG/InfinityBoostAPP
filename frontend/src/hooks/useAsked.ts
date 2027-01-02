import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useSearchParams } from 'react-router'

export const PAGE_SIZES = [25, 50, 100] as const

/** What is asked of a list whose pages the API makes. */
export interface Asked {
  search: string
  /** The column that puts it in order. Empty: the newest go first. */
  sort: string
  direction: 'asc' | 'desc'
  page: number
  size: number
}

/** Another page, or how many pages on from the one that was asked for last. */
export type ToPage = number | ((asked: number) => number)
/** What changes of it. */
export type AskedChange = Partial<Omit<Asked, 'page'>> & { page?: ToPage }

export const pageFrom = (page: ToPage, asked: number) => (typeof page === 'function' ? page(asked) : page)

const pageIn = (address: URLSearchParams) => {
  const page = Number(address.get('page'))
  return Number.isInteger(page) && page > 0 ? page : 1
}

/** What is asked of a list, in the address: whoever comes back finds it as it was, and a card opens it with its filter. `names`: its filters.
 *  Any change but another page begins at the first one. */
export function useAsked<Filter extends string = never>(...names: Filter[]) {
  const [params, setParams] = useSearchParams()
  const read = params.toString()

  const { asked, filters, forApi } = useMemo(() => {
    const said = new URLSearchParams(read), size = Number(said.get('size'))
    const asked: Asked = {
      search: said.get('search') ?? '', sort: said.get('sort') ?? '', direction: said.get('direction') === 'desc' ? 'desc' : 'asc',
      page: pageIn(said), size: PAGE_SIZES.find((one) => one === size) ?? PAGE_SIZES[0],
    }
    return {
      asked,
      filters: Object.fromEntries(names.map((name) => [name, said.get(name) ?? ''])) as Record<Filter, string>,
      forApi: {
        search: asked.search || undefined, sort: asked.sort || undefined, direction: asked.sort ? asked.direction : undefined,
        page: asked.page, page_size: asked.size as number,
      },
    }
    // The names of the filters are written in the page and do not change
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [read])

  const ask = useCallback((change: AskedChange | Partial<Record<Filter, string>>) => {
    // As it is now, and not as the page read it last: of two filters that change almost at once, the second would take the first one out,
    // and who presses "Next page" twice in a row would go only one page on
    const next = new URLSearchParams(window.location.search), asked = pageIn(next)
    next.delete('page')
    for (const [name, said] of Object.entries(change)) {
      const value = typeof said === 'function' ? pageFrom(said, asked) : said
      // What it is without saying it is not written
      const isUsual = !value || (name === 'page' && value === 1) || (name === 'size' && value === PAGE_SIZES[0]) || (name === 'direction' && value === 'asc')
      if (isUsual) next.delete(name)
      else next.set(name, String(value))
    }
    setParams(next, { replace: true })
  }, [setParams])

  return { asked, filters, forApi, ask }
}

/** What is written in a box whose value is in the address. The address has it a moment later than the box, and if the box waited for it, the
 *  browser would forget a day whose year is half written. It is said when whoever writes stops. */
export function useWritten(value: string, say: (written: string) => void) {
  const [written, setWritten] = useState(value)
  const said = useRef(value), sayIt = useRef(say)
  sayIt.current = say
  useEffect(() => {
    if (written === said.current) return
    const timer = setTimeout(() => {
      said.current = written
      sayIt.current(written)
    }, 300)
    return () => clearTimeout(timer)
  }, [written])
  // The address can change without the box: all the filters can be cleared at once
  useEffect(() => {
    if (value === said.current) return
    said.current = value
    setWritten(value)
  }, [value])
  return [written, setWritten] as const
}
