import { useRef, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { Behind, CloseButton, useWindow } from '../../ui/Modal'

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
  const box = useWindow(isOpen, onClose, closeButtonRef)

  if (!isOpen) return null

  return createPortal(
    <div className="fixed inset-0 z-[80]" data-lenis-prevent>
      <Behind onClick={onClose} />

      {/* Panel */}
      <div
        ref={box}
        className={`fixed right-0 top-0 bottom-0 ${widthClasses[width]} bg-wow-card border-l border-gray-700 shadow-2xl animate-slide-panel-in flex flex-col h-full`}
        role="dialog"
        aria-modal="true"
        aria-label={title}
      >
        {/* Sticky Header */}
        <div className="flex items-center justify-between gap-3 pl-6 pr-3 py-2 border-b border-gray-700 bg-wow-card shrink-0">
          <h2 className="text-lg font-bold text-white min-w-0 break-words">
            {title}
          </h2>
          <CloseButton ref={closeButtonRef} name="Close panel" onClick={onClose} />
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
