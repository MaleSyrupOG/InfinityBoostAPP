import { useState, useEffect, useRef, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { AlertTriangle, Loader2 } from 'lucide-react'
import { Behind, useWindow } from '../../ui/Modal'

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
  // It begins on the answer that changes nothing
  const cancelButton = useRef<HTMLButtonElement>(null)
  // While its answer is on its way it goes on, and a question that closes would say that it does not
  const leave = isPending ? () => {} : onCancel
  const box = useWindow(isOpen, leave, cancelButton)

  // Reset input when modal opens/closes
  useEffect(() => {
    if (!isOpen) {
      setConfirmInput('')
    }
  }, [isOpen])

  if (!isOpen) return null

  const isDanger = variant === 'danger'
  const iconColor = isDanger ? 'text-red-400' : 'text-yellow-400'

  const confirmDisabled =
    isPending ||
    !isReady ||
    (requireConfirmText !== undefined && confirmInput !== requireConfirmText)

  return createPortal(
    <div className="fixed inset-0 z-[90] flex items-center justify-center p-4">
      <Behind onClick={leave} />
      <div
        ref={box}
        className="relative bg-wow-card rounded-xl shadow-xl border border-gray-700 max-w-md w-full max-h-full overflow-y-auto p-6 animate-fade-in"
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
          className="text-lg font-bold text-white text-center mt-3"
        >
          {title}
        </h2>

        <p
          id="confirm-action-message"
          className="text-sm text-gray-400 text-center mt-2 break-words"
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
            className="btn-secondary text-sm"
            disabled={isPending}
          >
            {cancelLabel}
          </button>
          {!isNotice && (
            <button
              type="button"
              onClick={onConfirm}
              disabled={confirmDisabled}
              className={`${isDanger ? 'btn-danger' : 'btn-primary'} text-sm`}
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
    </div>,
    document.body,
  )
}
