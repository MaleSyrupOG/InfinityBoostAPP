import { useState, useRef, useEffect, useCallback, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { CheckCircle, AlertCircle, AlertTriangle, X } from 'lucide-react'
import { ToastContext, type Toast } from './useToast'

const MAX_TOASTS = 3
const SUCCESS_DURATION_MS = 3000
const ERROR_DURATION_MS = 8000

function ToastCard({
  toast,
  onRemove,
}: {
  toast: Toast
  onRemove: (id: string) => void
}) {
  const Icon = toast.type === 'success'
    ? CheckCircle
    : toast.type === 'warning'
      ? AlertTriangle
      : AlertCircle

  const bgClass = toast.type === 'success'
    ? 'bg-green-900/90 border-green-700 text-green-200'
    : toast.type === 'warning'
      ? 'bg-yellow-900/90 border-yellow-700 text-yellow-200'
      : 'bg-red-900/90 border-red-700 text-red-200'

  return (
    <div
      className={`pointer-events-auto min-w-[320px] max-w-[420px] rounded-lg shadow-lg border px-4 py-3 flex items-start gap-3 animate-toast-in ${bgClass}`}
      role="alert"
    >
      <Icon size={20} className="shrink-0 mt-0.5 text-current" />
      <div className="flex-1 min-w-0">
        <p className="font-medium text-sm text-white">{toast.title}</p>
        {toast.message && (
          <p className="text-xs mt-0.5">{toast.message}</p>
        )}
      </div>
      <button
        type="button"
        onClick={() => onRemove(toast.id)}
        className="ml-auto p-1 rounded hover:bg-white/10 transition-colors shrink-0"
        aria-label="Dismiss notification"
      >
        <X size={16} />
      </button>
    </div>
  )
}

function ToastContainer({
  toasts,
  onRemove,
}: {
  toasts: Toast[]
  onRemove: (id: string) => void
}) {
  if (toasts.length === 0) return null

  return createPortal(
    <div className="fixed top-4 right-4 z-[100] flex flex-col gap-2 pointer-events-none">
      {toasts.map((toast) => (
        <ToastCard key={toast.id} toast={toast} onRemove={onRemove} />
      ))}
    </div>,
    document.body,
  )
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([])
  const timersRef = useRef<Map<string, ReturnType<typeof setTimeout>>>(
    new Map(),
  )

  const removeToast = useCallback((id: string) => {
    setToasts((prev) => prev.filter((t) => t.id !== id))
    const timer = timersRef.current.get(id)
    if (timer) {
      clearTimeout(timer)
      timersRef.current.delete(id)
    }
  }, [])

  const addToast = useCallback(
    (input: Omit<Toast, 'id'>) => {
      const id = crypto.randomUUID()

      // Sanitize message: FastAPI 422 returns detail as an array of objects,
      // which would crash React if rendered directly.
      if (input.message != null && typeof input.message !== 'string') {
        try {
          if (Array.isArray(input.message)) {
            input = { ...input, message: (input.message as Array<{ msg?: string }>).map(e => e.msg || JSON.stringify(e)).join('; ') }
          } else {
            input = { ...input, message: JSON.stringify(input.message) }
          }
        } catch {
          input = { ...input, message: 'An error occurred' }
        }
      }
      const WARNING_DURATION_MS = 6000
      const duration =
        input.type === 'success' ? SUCCESS_DURATION_MS
        : input.type === 'warning' ? WARNING_DURATION_MS
        : ERROR_DURATION_MS

      setToasts((prev) => {
        let next = [...prev]
        while (next.length >= MAX_TOASTS) {
          const oldest = next[0]
          const oldTimer = timersRef.current.get(oldest.id)
          if (oldTimer) {
            clearTimeout(oldTimer)
            timersRef.current.delete(oldest.id)
          }
          next = next.slice(1)
        }
        return [...next, { ...input, id }]
      })

      const timer = setTimeout(() => {
        setToasts((prev) => prev.filter((t) => t.id !== id))
        timersRef.current.delete(id)
      }, duration)
      timersRef.current.set(id, timer)
    },
    [],
  )

  useEffect(() => {
    const timers = timersRef.current
    return () => {
      for (const timer of timers.values()) {
        clearTimeout(timer)
      }
      timers.clear()
    }
  }, [])

  return (
    <ToastContext.Provider value={{ addToast }}>
      {children}
      <ToastContainer toasts={toasts} onRemove={removeToast} />
    </ToastContext.Provider>
  )
}
