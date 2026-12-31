import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { formatCount } from '../../../utils/format'

const TONES = {
  amber: { name: 'text-amber-400', open: 'bg-amber-500/20 border-amber-500' },
  blue: { name: 'text-blue-400', open: 'bg-blue-500/20 border-blue-500' },
  green: { name: 'text-green-400', open: 'bg-green-500/20 border-green-500' },
  orange: { name: 'text-orange-400', open: 'bg-orange-500/20 border-orange-500' },
  purple: { name: 'text-purple-400', open: 'bg-purple-500/20 border-purple-500' },
}
export type Tone = keyof typeof TONES

/** Some orders of a list that are in the same moment. */
export function OrderGroup({ name, count, tone, children }: { name: string; count: number; tone: Tone; children: ReactNode }) {
  return (
    <section aria-label={name}>
      <h2 className={`text-xs font-body font-bold uppercase tracking-wide mb-2 ${TONES[tone].name}`}>
        {name} ({formatCount(count)})
      </h2>
      <div className="space-y-2">{children}</div>
    </section>
  )
}

/** The rows of a list while it waits. */
export const GreyRows = () => (
  <div role="status" aria-label="Loading" className="space-y-2">
    {[1, 2, 3].map((n) => <div key={n} className="h-24 bg-wow-accent/60 rounded-lg animate-pulse" />)}
  </div>
)

interface OrderRowProps {
  number: string
  /** What was bought. */
  name: string
  about?: ReactNode
  /** What they get, at the other side, and its state under it. */
  gold: ReactNode
  corner?: ReactNode
  /** Under all of it. */
  children?: ReactNode
  tone: Tone
  isOpen?: boolean
  onOpen?: () => void
  /** It has a page of its own. */
  to?: string
}

/** An order in a list of a booster, or a raid run. */
export function OrderRow({ number, name, about, gold, corner, children, tone, isOpen, onOpen, to }: OrderRowProps) {
  const className = `block w-full text-left p-4 rounded-lg transition-colors border ${
    isOpen ? TONES[tone].open : 'bg-midnight-void/50 hover:bg-midnight-void/70 border-transparent'
  }`
  const says = (
    <>
      <span className="flex items-start justify-between gap-2">
        <span className="flex-1 min-w-0">
          <span className="block font-bold text-wow-gold">{number}</span>
          <span className="block text-sm text-gray-300 truncate">{name}</span>
          {about && <span className="block text-xs text-gray-500 mt-1 break-words">{about}</span>}
        </span>
        <span className="flex flex-col items-end gap-1 shrink-0 text-right">
          <span className="text-sm font-medium text-green-400">{gold}</span>
          {corner}
        </span>
      </span>
      {children}
    </>
  )
  return to ? <Link to={to} className={className}>{says}</Link>
    : <button type="button" onClick={onOpen} aria-current={isOpen || undefined} className={className}>{says}</button>
}
