import { formatGold, goldColor } from '../utils/format'

/** The tick to pay with a balance. `name`: "affiliate" or "milestone". There is none without gold in it. */
export function UseBalance({ name, has, isUsed, onChange }: { name: string; has: number; isUsed: boolean; onChange: (isUsed: boolean) => void }) {
  if (!has) return null
  return (
    <label className="flex items-center gap-3 min-h-[44px] text-sm cursor-pointer">
      <input type="checkbox" className="w-5 h-5 shrink-0" checked={isUsed} onChange={(e) => onChange(e.target.checked)} />
      Use my {name} balance ({formatGold(has)})
    </label>
  )
}

interface PriceSumProps {
  /** What it costs, and what comes off it, which is below zero. A line of nothing is not there. */
  lines: [name: string, gold: number][]
  toPay: number
  /** It is being worked out again. */
  isBusy?: boolean
}

/** The one sum before something is ordered, right over the button that orders it. */
export default function PriceSum({ lines, toPay, isBusy = false }: PriceSumProps) {
  return (
    <div role="group" aria-label="Price" aria-busy={isBusy} className="bg-midnight-deep rounded-lg p-3 text-sm">
      <dl className="space-y-2">
        {lines.filter(([, gold]) => gold !== 0).map(([name, gold]) => (
          <div key={name} className="flex justify-between gap-3">
            <dt className="text-gray-400 min-w-0 break-words">{name}</dt>
            <dd className="text-right shrink-0">{gold < 0 ? `−${formatGold(-gold)}` : formatGold(gold)}</dd>
          </div>
        ))}
        <div className="flex justify-between gap-3 font-bold border-t border-gray-700 pt-2">
          <dt>You pay</dt>
          <dd className={`text-right ${goldColor(toPay)}`}>{formatGold(toPay)}</dd>
        </div>
      </dl>
    </div>
  )
}
