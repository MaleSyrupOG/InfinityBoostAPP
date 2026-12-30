import type { MouseEvent, ReactNode } from 'react'

export interface CardLine {
  name: string
  /** Without it, there is no line. */
  value: ReactNode
}

interface RowCardProps {
  /** What says which one it is: the number of an order, the name of somebody. */
  title: ReactNode
  /** Next to it, at the other side: its state. */
  corner?: ReactNode
  lines: CardLine[]
  /** Its buttons, and what one of them opens. */
  children?: ReactNode
  onOpen?: () => void
}

/** What to do when somebody presses a row or a card, and not one of its links or buttons, which do their own thing. */
export const pressed = (open: () => void) => (event: MouseEvent) => {
  if (!(event.target as Element).closest('a, button')) open()
}

/** What a table cuts because it does not fit in its column is whole here, and it goes to the next line. */
const WHOLE = 'min-w-0 [&_*]:min-w-0 break-words [&_.truncate]:whitespace-normal [&_.flex-wrap]:justify-end'

/** A row of a list on a phone, where a table does not fit. It goes in a <ul>. */
export default function RowCard({ title, corner, lines, children, onOpen }: RowCardProps) {
  return (
    <li
      onClick={onOpen && pressed(onOpen)}
      className={`rounded-lg border border-gray-700/50 bg-wow-accent/40 p-4 text-sm${onOpen ? ' cursor-pointer hover:bg-wow-accent/60 transition-colors' : ''}`}
    >
      <div className="flex items-start justify-between gap-3">
        <div className={`${WHOLE} font-medium`}>{title}</div>
        {corner && <div className="flex items-start gap-2 shrink-0 max-w-[60%]">{corner}</div>}
      </div>
      <dl className="mt-3 space-y-2">
        {lines.filter(({ value }) => value != null && value !== '' && value !== false).map(({ name, value }) => (
          <div key={name} className="flex items-start justify-between gap-4">
            <dt className="text-gray-400 shrink-0">{name}</dt>
            <dd className={`${WHOLE} text-right text-gray-300`}>{value}</dd>
          </div>
        ))}
      </dl>
      {/* A press that misses one of them does nothing, and neither does one in what they open, which can cover the whole screen */}
      {children && <div onClick={(event) => event.stopPropagation()} className="mt-3 pt-3 border-t border-gray-700/50 cursor-default">{children}</div>}
    </li>
  )
}
