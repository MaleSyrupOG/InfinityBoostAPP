import { useCallback, useLayoutEffect, useRef, useState } from 'react'

/** What scrolls an element: a panel has a scroll of its own, and the other pages the one of the window. */
export function scrollerOf(element: HTMLElement): Element {
  for (let parent = element.parentElement; parent && parent !== document.body; parent = parent.parentElement) {
    if (/auto|scroll/.test(getComputedStyle(parent).overflowY)) return parent
  }
  return document.documentElement
}

/** All of it on the screen, or its start if it is longer. */
export function show(place: HTMLElement) {
  place.scrollIntoView({ block: place.offsetHeight > scrollerOf(place).clientHeight ? 'start' : 'nearest', behavior: 'instant' })
}

/** A form that opens in the place of its button. Whoever asks for it has it on the screen, with the focus in its first field. When it closes, the
 *  page is where it was and the focus is on the button, or on the place if there is no button any more.
 *  `isPossible`: what the run says now. Once it is not, the form is closed, and `isCut` says so until it is possible again.
 *  `isOpenAtFirst`: it is there with the page, and nobody asked for it. */
export function useInPlace({ isPossible = true, isOpenAtFirst = false } = {}) {
  const [isAsked, setIsAsked] = useState(isOpenAtFirst), [isCut, setIsCut] = useState(false)
  const place = useRef<HTMLDivElement>(null), button = useRef<HTMLButtonElement>(null)
  const top = useRef<number | null>(null)  // of the place, on the screen, when they asked for it
  const wasOpen = useRef(false)
  const isOpen = isAsked && isPossible

  const open = () => {
    top.current = place.current!.getBoundingClientRect().top
    setIsAsked(true)
  }

  /** The ref of the form, which can come later than its place: some of them read something first. */
  const form = useCallback((element: HTMLElement | null) => {
    if (!element || top.current === null) return
    const first = element.querySelector<HTMLElement>('input:enabled, select:enabled, textarea:enabled') ?? element
    first.focus({ preventScroll: true })
    if (place.current) show(place.current)
  }, [])

  useLayoutEffect(() => {
    if (isPossible) setIsCut(false)
    else if (isAsked) {
      setIsAsked(false)
      setIsCut(true)
    }
    const isClosed = wasOpen.current && !isOpen
    wasOpen.current = isOpen
    if (!isClosed || !place.current) return
    if (!isPossible && top.current === null) {  // nobody asked for it nor closed it: whoever reads or writes something else stays there
      if (document.activeElement === document.body) place.current.focus({ preventScroll: true })
      return
    }
    ;(button.current ?? place.current).focus({ preventScroll: true })
    if (top.current === null) show(place.current)
    else scrollerOf(place.current).scrollBy({ top: place.current.getBoundingClientRect().top - top.current, behavior: 'instant' })
    top.current = null
  }, [isAsked, isOpen, isPossible])

  return { isOpen, isCut, open, close: () => setIsAsked(false), place, button, form }
}
