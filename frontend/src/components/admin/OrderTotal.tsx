import type { Order } from '../../services/api'
import { goldInASum, orderPrice, priceColor } from '../../utils/format'
import { sumOf } from '../../utils/price'
import { DetailRow } from './shared'

/** What an order costs, for the admins: its Total and, if something came off it, what it starts from. Its customer reads the same (OrderLookup.tsx), and
 *  here the names have the capitals of a panel, as in Discord. */
export default function OrderTotal({ order }: { order: Order }) {
  return (
    <>
      {sumOf(order).map(({ name, gold, isBack }) => (
        <DetailRow
          key={name} isWhole label={name.replace(/ ([a-z])(\w*(?: \([\d.]+%\))?)$/, (_, first: string, rest: string) => ` ${first.toUpperCase()}${rest}`)}
          value={<>{goldInASum(gold)}{isBack && <span className="block text-xs text-gray-400">Given back</span>}</>}
        />
      ))}
      <DetailRow label="Total" value={orderPrice(order)} className={priceColor(order)} />
    </>
  )
}
