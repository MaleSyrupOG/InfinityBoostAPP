import type { ReactNode } from 'react'
import { formatGold } from '../../../utils/format'

interface DetailRowProps {
  label: string
  value?: ReactNode
  /** In place of the value, for what is more than a text. */
  children?: ReactNode
  mono?: boolean
  gold?: boolean
  /** The name goes to the next line, and not the value, which is an amount. As in Fact. */
  isWhole?: boolean
  className?: string
}

/** What something is called and what it is worth, in one line. */
export function DetailRow({ label, value, children, mono, gold, isWhole, className }: DetailRowProps) {
  const valueClass = className ?? (gold && value !== formatGold(0) ? 'text-wow-gold' : 'text-white')  // as goldColor
  return (
    <div className={`flex justify-between gap-3 ${isWhole ? 'items-start' : 'items-center'}`}>
      <span className={`text-gray-400 text-sm ${isWhole ? 'min-w-0 break-words' : ''}`}>{label}</span>
      {children ?? <span className={`text-sm text-right ${isWhole ? 'shrink-0' : 'min-w-0 break-words'} ${mono ? 'font-mono' : ''} ${valueClass}`}>{value}</span>}
    </div>
  )
}
