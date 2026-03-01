import { useEffect, useRef, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { X } from 'lucide-react'
import { lockScroll, unlockScroll } from './scrollLock'

interface SlidePanelProps {
  isOpen: boolean
  onClose: () => void
  title: string
  children: ReactNode
  footer?: ReactNode
  width?: 'md' | 'lg' | 'xl'
}

const widthClasses: Record<NonNullable<SlidePanelProps['width']>, string> = {
  md: 'w-full md:w-[420px] lg:w-1/3',
  lg: 'w-full md:w-[520px] lg:w-2/5',
  xl: 'w-full md:w-[640px] lg:w-1/2',
}

export function SlidePanel({
  isOpen,
  onClose,
  title,
  children,
  footer,
  width = 'md',
}: SlidePanelProps) {
  const closeButtonRef = useRef<HTMLButtonElement>(null)

  // Focus close button when panel opens
  useEffect(() => {
    if (isOpen) {
      // Defer focus to after the portal renders
      const id = requestAnimationFrame(() => {
        closeButtonRef.current?.focus()
      })
      return () => cancelAnimationFrame(id)
    }
  }, [isOpen])

  // Escape key handler
  useEffect(() => {
    if (!isOpen) return

    function handleKeyDown(e: KeyboardEvent) {
      if (e.key === 'Escape') {
        onClose()
      }
    }

    document.addEventListener('keydown', handleKeyDown)
    return () => document.removeEventListener('keydown', handleKeyDown)
  }, [isOpen, onClose])

  // Body scroll lock (shared counter)
  useEffect(() => {
    if (!isOpen) return

    lockScroll()
    return () => {
      unlockScroll()
    }
  }, [isOpen])

  if (!isOpen) return null

  return createPortal(
    <div className="fixed inset-0 z-[80]" data-lenis-prevent>
      {/* Backdrop */}
      <div
        className="absolute inset-0 bg-black/50 animate-fade-in"
        onClick={onClose}
        aria-hidden="true"
      />

      {/* Panel */}
      <div
        className={`fixed right-0 top-0 bottom-0 ${widthClasses[width]} bg-wow-card border-l border-gray-700 shadow-2xl animate-slide-panel-in flex flex-col h-full`}
        role="dialog"
        aria-modal="true"
        aria-label={title}
      >
        {/* Sticky Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-gray-700 bg-wow-card shrink-0">
          <h2 className="text-lg font-semibold text-white truncate pr-4">
            {title}
          </h2>
          <button
            ref={closeButtonRef}
            type="button"
            onClick={onClose}
            className="p-1.5 rounded hover:bg-wow-accent/50 text-gray-400 hover:text-white transition-colors"
            aria-label="Close panel"
          >
            <X size={20} />
          </button>
        </div>

        {/* Scrollable Content */}
        <div className="flex-1 min-h-0 overflow-y-auto overscroll-contain px-6 py-4">
          {children}
        </div>

        {/* Sticky Footer */}
        {footer && (
          <div className="px-6 py-4 border-t border-gray-700 bg-wow-card shrink-0">
            {footer}
          </div>
        )}
      </div>
    </div>,
    document.body,
  )
}
