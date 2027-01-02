import { useLayoutEffect, useRef } from 'react'
import { useLocation, useNavigationType } from 'react-router'
import { scrollerOf } from './useInPlace'

/** Where a list was when somebody left it for one of its rows. Only the last one: nobody comes back to two. */
let left: { address: string; top: number } | null = null

/** For a list whose rows have a page of their own: whoever comes back from one, with the browser or with the button of that page, finds the
 *  list where it was. Its filters are in the address, which the page gets in its state. `isReady`: the rows are there. */
export function useListPlace(isReady: boolean) {
  const { pathname, search, state } = useLocation()
  const isBack = useNavigationType() === 'POP' || state?.isBack === true
  const list = useRef<HTMLDivElement>(null)

  useLayoutEffect(() => {
    if (!isReady || !left) return
    if (isBack && left.address === pathname + search && list.current) scrollerOf(list.current).scrollTop = left.top
    left = null
    // Once, when the rows come: after that, whoever looks at the list moves it
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isReady])

  return {
    list,
    /** For the link to the page of a row. */
    leave: {
      state: { list: search },
      remember: () => {
        if (list.current) left = { address: pathname + search, top: scrollerOf(list.current).scrollTop }
      },
    },
  }
}
