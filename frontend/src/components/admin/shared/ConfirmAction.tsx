import { useState, useEffect, useRef, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { AlertTriangle, Loader2 } from 'lucide-react'
import { lockScroll, unlockScroll } from './scrollLock'

interface ConfirmActionProps {
  isOpen: boolean
  onConfirm: () => void
  onCancel: () => void
  title: string
  message: string
  confirmLabel?: string
  cancelLabel?: string
  variant?: 'danger' | 'warning'
  requireConfirmText?: string
  isPending?: boolean
  /** What it asks for in `children` is complete. */
  isReady?: boolean
  /** There is nothing to confirm: only the button that closes it. */
  isNotice?: boolean
  /** What else it asks for, between the message and the text to confirm. */
  children?: ReactNode
}

export function ConfirmAction({
  isOpen,
  onConfirm,
  onCancel,
  title,
  message,
  confirmLabel = 'Confirm',
  cancelLabel = 'Cancel',
  variant = 'danger',
  requireConfirmText,
  isPending = false,
  isReady = true,
  isNotice = false,
  children,
}: ConfirmActionProps) {
  const [confirmInput, setConfirmInput] = useState('')
  const cancelButton = useRef<HTMLButtonElement>(null)

  // Reset input when modal opens/closes
  useEffect(() => {
    if (!isOpen) {
      setConfirmInput('')
    }
  }, [isOpen])

  // The keyboard is in the question while it is open, on the answer that changes nothing, and then where it was
  useEffect(() => {
    if (!isOpen) return
    const before = document.activeElement as HTMLElement | null
    cancelButton.current?.focus()
    return () => before?.focus()
  }, [isOpen])

  // Escape key handler. It is only for the question: the panel under it, which hears that key too, stays
  useEffect(() => {
    if (!isOpen) return

    function handleKeyDown(e: KeyboardEvent) {
      if (e.key === 'Escape') {
        e.stopPropagation()
        onCancel()
      }
    }

    document.addEventListener('keydown', handleKeyDown, true)
    return () => document.removeEventListener('keydown', handleKeyDown, true)
  }, [isOpen, onCancel])

  // Body scroll lock (shared counter)
  useEffect(() => {
    if (!isOpen) return

    lockScroll()
    return () => {
      unlockScroll()
    }
  }, [isOpen])

  if (!isOpen) return null

  const isDanger = variant === 'danger'
  const iconColor = isDanger ? 'text-red-400' : 'text-yellow-400'

  const confirmDisabled =
    isPending ||
    !isReady ||
    (requireConfirmText !== undefined && confirmInput !== requireConfirmText)

  const confirmButtonClass = isDanger
    ? 'px-4 py-2 rounded text-sm border-2 border-red-500 text-red-400 hover:bg-red-500/20 transition-colors disabled:opacity-40 disabled:cursor-not-allowed'
    : 'px-4 py-2 rounded text-sm border-2 border-yellow-500 text-yellow-400 hover:bg-yellow-500/20 transition-colors disabled:opacity-40 disabled:cursor-not-allowed'

  return createPortal(
    <>
      {/* Backdrop */}
      <div
        className="fixed inset-0 z-[90] bg-black/60 animate-fade-in"
        onClick={onCancel}
        aria-hidden="true"
      />

      {/* Modal */}
      <div className="fixed inset-0 z-[91] flex items-center justify-center p-4">
        <div
          className="bg-wow-card rounded-lg shadow-xl border border-gray-700 max-w-md w-full max-h-full overflow-y-auto p-6 animate-fade-in"
          role="alertdialog"
          aria-modal="true"
          aria-labelledby="confirm-action-title"
          aria-describedby="confirm-action-message"
        >
          <div className="flex justify-center">
            <AlertTriangle size={40} className={iconColor} />
          </div>

          <h2
            id="confirm-action-title"
            className="text-lg font-semibold text-white text-center mt-3"
          >
            {title}
          </h2>

          <p
            id="confirm-action-message"
            className="text-sm text-gray-400 text-center mt-2"
          >
            {message}
          </p>

          {children}

          {requireConfirmText !== undefined && (
            <div className="mt-4">
              <p className="text-xs text-gray-500 text-center">
                Type <span className="font-bold text-gray-300">{requireConfirmText}</span> to confirm
              </p>
              <input
                type="text"
                aria-label={`Type ${requireConfirmText} to confirm`}
                value={confirmInput}
                onChange={(e) => setConfirmInput(e.target.value)}
                className="input text-center mt-2"
                autoComplete="off"
                spellCheck={false}
              />
            </div>
          )}

          <div className="flex items-center justify-center gap-3 mt-6">
            <button
              ref={cancelButton}
              type="button"
              onClick={onCancel}
              className="px-4 py-2 rounded text-sm text-gray-400 hover:text-white hover:bg-gray-700 transition-colors"
              disabled={isPending}
            >
              {cancelLabel}
            </button>
            {!isNotice && (
              <button
                type="button"
                onClick={onConfirm}
                disabled={confirmDisabled}
                className={confirmButtonClass}
              >
                {isPending ? (
                  <Loader2 size={16} className="animate-spin mx-auto" />
                ) : (
                  confirmLabel
                )}
              </button>
            )}
          </div>
        </div>
      </div>
    </>,
    document.body,
  )
}
