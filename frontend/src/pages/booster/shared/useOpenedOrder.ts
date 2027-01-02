import { useEffect, useRef } from 'react'
import { useLocation, useNavigate, useSearchParams } from 'react-router'

/** From `lg` on there is room for the list and the order side by side. */
export const isSideBySide = () => window.matchMedia('(min-width: 1024px)').matches

/** Which order of a list is open. Its number is in the address: without room for both it takes the place of the list, and the button of a phone
 *  that goes back leads to the list too, and not out of the page.
 *  `isReading`: the lists are being read. An order that goes from one to another is in none of them for a moment, and it stays open. */
export function useOpenedOrder<T extends { order_number: string }>(orders: T[], isReading: boolean) {
  const [params, setParams] = useSearchParams()
  const { state } = useLocation(), navigate = useNavigate()
  const last = useRef<T>(undefined)
  const number = params.get('order')
  const found = orders.find((one) => one.order_number === number)
  useEffect(() => { if (found) last.current = found })
  const opened = found ?? (isReading && last.current?.order_number === number ? last.current : undefined)

  // It left the lists. If it comes back, it is not because somebody asked for it.
  const isGone = !!number && !opened && !isReading
  useEffect(() => { if (isGone) setParams({}, { replace: true }) }, [isGone, setParams])

  return {
    opened,
    open: (one: string) => {
      const isAnotherPage = !opened && !isSideBySide()
      setParams({ order: one }, { replace: !isAnotherPage, state: isAnotherPage ? { fromTheList: true } : null })
    },
    close: () => (state?.fromTheList ? navigate(-1) : setParams({}, { replace: true })),
  }
}
