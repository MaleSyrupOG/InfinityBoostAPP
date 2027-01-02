import { useLayoutEffect, useRef, type ReactNode } from 'react'
import { useLocation } from 'react-router'
import EmptyState from '../../../components/EmptyState'
import PageTitle from '../../../components/PageTitle'
import { scrollerOf } from '../../../hooks/useInPlace'
import { pageName } from '../../../utils/panels'
import { isSideBySide } from './useOpenedOrder'

interface ListAndDetailProps {
  /** Under the title of the page. */
  underTitle?: ReactNode
  list: ReactNode
  /** How many orders it has. Undefined while it is not known. */
  count?: number
  /** The number of the order that is open. */
  opened?: string
  /** What it shows. */
  children: ReactNode
  onBack: () => void
}

/** A list of orders, and the one that somebody opens: next to it, or in its place if there is no room for both. Then going back finds the list
 *  where it was, with the focus on that order. */
export default function ListAndDetail({ underTitle, list, count, opened, children, onBack }: ListAndDetailProps) {
  const theList = useRef<HTMLDivElement>(null), detail = useRef<HTMLElement>(null)
  const from = useRef<{ top: number; row: HTMLElement | null }>(null)
  const before = useRef<string>(undefined)
  const page = pageName(useLocation().pathname)

  useLayoutEffect(() => {
    if (before.current === opened) return
    const wasOpen = !!before.current, scroller = scrollerOf(theList.current!)
    before.current = opened
    if (opened && !isSideBySide()) {
      scroller.scrollTop = 0
      detail.current!.focus({ preventScroll: true })
    } else if (opened) {  // the list stays on the screen with a long order, and the next one starts at its top
      if (detail.current!.getBoundingClientRect().top < scroller.getBoundingClientRect().top) detail.current!.scrollIntoView({ block: 'start', behavior: 'instant' })
    } else if (wasOpen && from.current) {
      scroller.scrollTop = from.current.top
      from.current.row?.focus({ preventScroll: true })
      from.current = null
    }
  }, [opened])

  /** Before the list goes: without it the page is shorter, and it forgets how far down it was. */
  const remember = (pressed: Element) => {
    from.current = isSideBySide() ? null : { top: scrollerOf(theList.current!).scrollTop, row: pressed.closest('button') }
  }

  const isEmpty = count === 0 && !opened  // there is nothing to put next to it

  return (
    <>
      <div className={`mb-6 ${opened ? 'max-lg:hidden' : ''}`}>
        <PageTitle />
        {underTitle}
      </div>
      <div className={`grid grid-cols-1 gap-6 ${isEmpty ? '' : 'lg:grid-cols-3'}`}>
        {/* As high as the screen lets it, less the header, the title and the space around them: the page does not scroll for a long list */}
        <div
          ref={theList}
          onClickCapture={(event) => remember(event.target as Element)}
          className={`min-w-0 space-y-6 lg:col-span-1 lg:self-start lg:sticky lg:top-0 lg:max-h-[calc(100vh-162px)] lg:overflow-y-auto ${opened ? 'max-lg:hidden' : ''}`}
        >
          {list}
        </div>
        {!isEmpty && (
          <div className={`min-w-0 lg:col-span-2 ${opened ? '' : 'max-lg:hidden'}`}>
            {opened ? (
              <>
                <button type="button" onClick={onBack} className="lg:hidden text-sm text-gray-400 hover:text-wow-gold min-h-[44px] inline-flex items-center">
                  ← {page}
                </button>
                <section ref={detail} tabIndex={-1} aria-label={`Order ${opened}`} className="scroll-mt-6 outline-none">{children}</section>
              </>
            ) : count !== undefined && (
              <div className="card p-8">
                <EmptyState variant="generic" title="Select an Order" description="Its details and what you can do with it are shown here." />
              </div>
            )}
          </div>
        )}
      </div>
    </>
  )
}
