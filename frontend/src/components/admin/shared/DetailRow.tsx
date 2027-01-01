import type { ReactNode } from 'react'
import { formatGold } from '../../../utils/format'

interface DetailRowProps {
  label: string
  value?: string
  /** In place of the value, for what is more than a text. */
  children?: ReactNode
  mono?: boolean
  gold?: boolean
  className?: string
}

/** What something is called and what it is worth, in one line. */
export function DetailRow({ label, value, children, mono, gold, className }: DetailRowProps) {
  const valueClass = className ?? (gold && value !== formatGold(0) ? 'text-wow-gold' : 'text-white')  // as goldColor
  return (
    <div className="flex justify-between items-center gap-3">
      <span className="text-gray-400 text-sm">{label}</span>
      {children ?? <span className={`text-sm text-right min-w-0 break-words ${mono ? 'font-mono' : ''} ${valueClass}`}>{value}</span>}
    </div>
  )
}
