import type { ReactNode } from 'react'

interface DetailRowProps {
  label: string
  value?: string
  /** In place of the value, for what is more than a text. */
  children?: ReactNode
  mono?: boolean
  gold?: boolean
  green?: boolean
  className?: string
}

/** What something is called and what it is worth, in one line. */
export function DetailRow({ label, value, children, mono, gold, green, className }: DetailRowProps) {
  const valueClass = className ?? (gold ? 'text-wow-gold' : green ? 'text-green-400' : 'text-white')
  return (
    <div className="flex justify-between items-center gap-3">
      <span className="text-gray-400 text-sm">{label}</span>
      {children ?? <span className={`text-sm text-right min-w-0 break-words ${mono ? 'font-mono' : ''} ${valueClass}`}>{value}</span>}
    </div>
  )
}
