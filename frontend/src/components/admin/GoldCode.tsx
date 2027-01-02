import { useQuery } from '@tanstack/react-query'
import { ordersApi, type CameWith, type Order } from '../../services/api'
import { formatGold } from '../../utils/format'
import { soldAs } from '../../utils/status'
import Field from '../ui/Field'

export interface GoldCodeValue {
  code: string
  without: boolean
}

export const NO_CODE: GoldCodeValue = { code: '', without: false }

/** What it is called, here and for the customer who writes it when they send the gold. */
export const PAYMENT_CODE = 'Payment Code'

/** Can it be sent? The API looks at the code, and says if it is the one of another order. */
export const saysCode = ({ code, without }: GoldCodeValue) => without || code.trim() !== ''

export const cameWith = ({ code, without }: GoldCodeValue): CameWith =>
  without ? { without_code: true } : { payment_code: code.trim() }

interface GoldCodeProps {
  order: Order
  /** How much, if the form does not ask for it. */
  gold?: number
  value: GoldCodeValue
  onChange: (value: GoldCodeValue) => void
}

/** Whose the gold of a customer is, and the code that came with it: several of them can send the same amount at once. */
export default function GoldCode({ order, gold, value, onChange }: GoldCodeProps) {
  // The lists have no code: it is only in the order itself.
  const { data } = useQuery({
    queryKey: ['order', order.id],
    queryFn: () => ordersApi.get(order.id),
    enabled: !order.verification_code,
  })
  const code = order.verification_code || data?.data?.verification_code
  const lines: [string, string][] = [
    ['Character', `${order.character_name}-${order.character_realm}`],
    ['Service', soldAs(order)],
    ...(gold === undefined ? [] : [['Gold', formatGold(gold)] as [string, string]]),
    // This gold can be of it: another admin was first, or the answer to the first try was lost
    ...(order.gold_paid > 0 ? [['Written down already', formatGold(order.gold_paid)] as [string, string]] : []),
  ]

  return (
    <div className="space-y-3">
      <div role="group" aria-label="Whose gold it is" className="bg-midnight-deep rounded-lg p-3">
        <dl className="space-y-1 text-sm">
          {lines.map(([label, text]) => (
            <div key={label} className="flex justify-between gap-3">
              <dt className="text-gray-400">{label}</dt>
              <dd className="text-white text-right break-words min-w-0">{text}</dd>
            </div>
          ))}
          <div className="flex justify-between gap-3">
            <dt className="text-gray-400">{PAYMENT_CODE}</dt>
            <dd className="font-mono text-wow-gold tracking-wider">{code ?? '...'}</dd>
          </div>
        </dl>
      </div>
      <Field label={`${PAYMENT_CODE} that came with the gold`} required={!value.without}>
        {(control) => (
          <input
            {...control}
            type="text"
            value={value.code}
            onChange={(e) => onChange({ ...value, code: e.target.value })}
            disabled={value.without}
            maxLength={64}
            placeholder="PAY-..."
            autoComplete="off"
            spellCheck={false}
            className="input w-full font-mono disabled:opacity-50"
          />
        )}
      </Field>
      <label className="flex items-start gap-2 text-sm text-gray-300">
        <input
          type="checkbox"
          checked={value.without}
          onChange={(e) => onChange({ ...value, without: e.target.checked })}
          className="mt-1 accent-wow-gold"
        />
        It came without a code. {order.status === 'cancelled' ? 'Its transaction' : 'The history of the order'} will say it.
      </label>
    </div>
  )
}
