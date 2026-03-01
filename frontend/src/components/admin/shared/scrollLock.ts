let scrollLockCount = 0

export function lockScroll(): void {
  scrollLockCount++
  if (scrollLockCount === 1) {
    // Lock both html and body — in standards mode the root scroller is
    // document.documentElement, so body-only lock is insufficient.
    const scrollbarWidth = window.innerWidth - document.documentElement.clientWidth
    document.body.style.overflow = 'hidden'
    document.documentElement.style.overflow = 'hidden'
    // Compensate for scrollbar disappearance to prevent layout shift
    if (scrollbarWidth > 0) {
      document.body.style.paddingRight = `${scrollbarWidth}px`
    }
  }
}

export function unlockScroll(): void {
  scrollLockCount = Math.max(0, scrollLockCount - 1)
  if (scrollLockCount === 0) {
    document.body.style.overflow = ''
    document.documentElement.style.overflow = ''
    document.body.style.paddingRight = ''
  }
}
