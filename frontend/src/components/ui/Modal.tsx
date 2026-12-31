import { useId, useLayoutEffect, useRef, type ReactNode, type Ref, type RefObject } from 'react'
import { createPortal } from 'react-dom'
import { X } from 'lucide-react'
import { lockScroll, unlockScroll } from '../admin/shared/scrollLock'

const TAKES_THE_KEYBOARD = 'a[href], button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex]:not([tabindex="-1"])'

/** The windows that are open. The last one is over the others, and the keys are for it. */
const windows: symbol[] = []

/** What every window does while it is open: the keyboard goes into it, on `first`, stays in it and then goes back where it was; Escape closes it,
 *  and not the one under it; and the page does not scroll. Returns the box of the window. */
export function useWindow(isOpen: boolean, onClose: () => void, first: RefObject<HTMLElement | null>): RefObject<HTMLDivElement | null> {
  const box = useRef<HTMLDivElement>(null), close = useRef(onClose)
  close.current = onClose

  // Before it is painted, and not after: a key that comes in between would go to what is under it
  useLayoutEffect(() => {
    if (!isOpen) return
    const it = Symbol('window'), before = document.activeElement as HTMLElement | null
    windows.push(it)
    lockScroll()
    // At once and not in the next frame: whoever writes in it before that frame would lose the focus, and the next key would go to the button
    first.current?.focus()

    function onKey(event: KeyboardEvent) {
      if (windows[windows.length - 1] !== it) return
      if (event.key === 'Escape') {
        event.stopPropagation()
        close.current()
      } else if (event.key === 'Tab') stayIn(box.current, event)
    }
    // Before anything else hears the key: what is under the window closes with Escape too
    document.addEventListener('keydown', onKey, true)
    return () => {
      document.removeEventListener('keydown', onKey, true)
      windows.splice(windows.indexOf(it), 1)
      unlockScroll()
      before?.focus({ preventScroll: true })
    }
  }, [isOpen, first])

  return box
}

/** From the last thing of the window to the first one, and the other way. What is in another box that is over it does its own thing. */
function stayIn(box: HTMLElement | null, event: KeyboardEvent) {
  const now = document.activeElement
  if (!box || (now && now !== document.body && !box.contains(now))) return
  const all = [...box.querySelectorAll<HTMLElement>(TAKES_THE_KEYBOARD)].filter((one) => one.getClientRects().length > 0)
  const [from, to] = event.shiftKey ? [all[0], all[all.length - 1]] : [all[all.length - 1], all[0]]
  if (now !== from && box.contains(now)) return
  event.preventDefault()
  to?.focus()
}

/** What is behind a window. A press on it closes the window. */
export const Behind = ({ onClick }: { onClick: () => void }) => (
  <div className="fixed inset-0 bg-black/60 animate-fade-in" onClick={onClick} aria-hidden="true" />
)

export const CloseButton = ({ name = 'Close', onClick, ref }: { name?: string; onClick: () => void; ref: Ref<HTMLButtonElement> }) => (
  <button
    ref={ref} type="button" aria-label={name} onClick={onClick}
    className="w-11 h-11 shrink-0 flex items-center justify-center rounded text-gray-400 hover:text-white hover:bg-wow-accent/50 transition-colors"
  >
    <X size={20} />
  </button>
)

const WIDTHS = { md: 'max-w-md', lg: 'max-w-lg', xl: 'max-w-2xl' }

interface ModalProps {
  isOpen: boolean
  onClose: () => void
  title: string
  children: ReactNode
  /** Its buttons. They stay on the screen while the rest scrolls. */
  footer?: ReactNode
  width?: keyof typeof WIDTHS
}

/** A window in the middle of the page. A question has its own (ConfirmAction), and what goes next to a list is in a SlidePanel. */
export default function Modal({ isOpen, onClose, title, children, footer, width = 'md' }: ModalProps) {
  const closeButton = useRef<HTMLButtonElement>(null), id = useId()
  const box = useWindow(isOpen, onClose, closeButton)
  if (!isOpen) return null

  return createPortal(
    <div className="fixed inset-0 z-[80] flex items-center justify-center p-4" data-lenis-prevent>
      <Behind onClick={onClose} />
      <div
        ref={box} role="dialog" aria-modal="true" aria-labelledby={id}
        className={`relative flex flex-col w-full ${WIDTHS[width]} max-h-full bg-wow-card border border-gray-700 rounded-xl shadow-xl animate-fade-in`}
      >
        <div className="flex items-center justify-between gap-3 pl-6 pr-3 py-2 border-b border-gray-700 shrink-0">
          <h2 id={id} className="text-lg font-bold text-white min-w-0 break-words">{title}</h2>
          <CloseButton ref={closeButton} onClick={onClose} />
        </div>
        <div className="flex-1 min-h-0 overflow-y-auto overscroll-contain px-6 py-4">{children}</div>
        {footer && <div className="px-6 py-4 border-t border-gray-700 shrink-0">{footer}</div>}
      </div>
    </div>,
    document.body,
  )
}
