import { createContext, useContext } from 'react'

export interface Toast {
  id: string
  type: 'success' | 'error' | 'warning'
  title: string
  message?: string
}

export interface ToastContextType {
  addToast: (toast: Omit<Toast, 'id'>) => void
}

export const ToastContext = createContext<ToastContextType | null>(null)

export function useToast(): ToastContextType {
  const ctx = useContext(ToastContext)
  if (!ctx) {
    throw new Error('useToast must be used within a ToastProvider')
  }
  return ctx
}
