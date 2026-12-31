import type { ReactNode } from 'react'
import { ArrowDown, ArrowUp, Minus, type LucideIcon } from 'lucide-react'
import HelpTooltip from '../admin/shared/HelpTooltip'
import { formatPercent } from '../../utils/format'

/** How much a figure went up or down since the same thing before, in whole percent. Under 1% it is about the same. Nothing before has no percentage. */
export function changeSince({ now, before }: { now: number; before: number }): number | null {
  if (!before) return null
  const percent = ((now - before) / Math.abs(before)) * 100
  return Math.abs(percent) < 1 ? 0 : Math.round(percent)
}

function Change({ percent }: { percent: number }) {
  if (!percent) return <Minus size={14} className="text-gray-500" />
  const Icon = percent > 0 ? ArrowUp : ArrowDown
  return (
    <span className={`flex items-center gap-0.5 text-xs font-medium ${percent > 0 ? 'text-green-400' : 'text-red-400'}`}>
      <Icon size={14} />
      {formatPercent(percent, true)}
    </span>
  )
}

interface StatCardProps {
  label: string
  /** Without it there is a dash: it is not known yet, or it could not be read. */
  value?: string | number | null
  icon?: LucideIcon
  /** The class of the colour of the number. */
  color?: string
  /** How much it went up or down, in percent (changeSince). `note` says since when. */
  change?: number | null
  note?: ReactNode
  /** What it counts, for whoever asks. */
  help?: string
}

/** A figure with its name over it. It opens nothing, so it does not move under the mouse. The names of a row are level, also when only some of the
 *  figures have a note. */
export default function StatCard({ label, value, icon: Icon, color = 'text-white', change, note, help }: StatCardProps) {
  return (
    <div className="min-w-0 h-full flex items-start gap-4 rounded-xl border border-midnight-purple/30 bg-midnight-deep px-3 py-2.5 sm:p-4">
      {Icon && <Icon className="hidden sm:block self-center w-5 h-5 shrink-0 text-gray-400" />}
      <div className="min-w-0 flex-1">
        <div className="mb-0.5 flex items-center gap-1 text-xs font-semibold uppercase tracking-wider leading-tight text-midnight-silver/70">
          <span className="min-w-0 break-words">{label}</span>
          {help && <HelpTooltip content={help} size={12} />}
        </div>
        <div className="flex flex-wrap items-center gap-x-2">
          <span className={`min-w-0 break-words text-lg sm:text-xl font-bold ${color}`}>{value ?? '—'}</span>
          {change != null && <Change percent={change} />}
        </div>
        {note && <div className="text-xs text-gray-400">{note}</div>}
      </div>
    </div>
  )
}

/** For three of them in a panel: its menu leaves no room for three amounts of gold on a tablet. */
export const THREE = 'sm:grid-cols-3 md:max-lg:grid-cols-2 md:max-lg:[&>:last-child]:col-span-2'

/** Some figures together. Two in each row on a phone, and the last one of an odd number has the whole line. `className` says how many from there on. */
export function StatCards({ children, className = '' }: { children: ReactNode; className?: string }) {
  return <div className={`grid grid-cols-2 gap-2 sm:gap-4 max-sm:[&>:last-child:nth-child(odd)]:col-span-2 ${className}`}>{children}</div>
}
