import type { ReactNode } from 'react'

/** For each <dl> of the page of an order. */
export const FACTS = 'space-y-2 text-sm sm:text-base'

/** What something is called and what it is worth, in one line of a <dl>: the value is at the right, and it goes to the next line if it is long.
 *  `isWhole`: the name does, and not the value, which is an amount. As in PriceSum. */
export default function Fact({ name, isWhole = false, children }: { name: string; isWhole?: boolean; children: ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-4">
      <dt className={`text-gray-400 ${isWhole ? 'min-w-0 break-words' : 'shrink-0'}`}>{name}</dt>
      <dd className={`text-right ${isWhole ? 'shrink-0' : 'min-w-0 break-words'}`}>{children}</dd>
    </div>
  )
}
