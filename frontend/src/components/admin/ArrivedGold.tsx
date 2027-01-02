import type { ReactNode } from 'react'
import Field from '../ui/Field'

/** Gold that came to a character of the platform, as it is written in a form. */
export interface Arrived {
  amount: string
  character: string
  realm: string
}

export const NOTHING_YET: Arrived = { amount: '', character: '', realm: '' }

/** The same for the API. */
export const whatArrived = ({ amount, character, realm }: Arrived) => ({
  gold_amount: parseInt(amount), character_received: character.trim(), realm_received: realm.trim(),
})

interface ArrivedGoldProps {
  value: Arrived
  onChange: (value: Arrived) => void
  /** Under how much arrived. */
  hint?: ReactNode
}

const FIELDS = [
  { name: 'amount', label: 'Gold that arrived', type: 'number', min: 1 },
  { name: 'character', label: 'Character that received it', type: 'text', maxLength: 50 },
  { name: 'realm', label: 'Its realm', type: 'text', maxLength: 100 },
] as const

/** What is still empty, for the line over the button of its form. */
export const missingOf = (value: Arrived) => FIELDS.map(({ name, label }) => !value[name].trim() && label)

/** How much gold arrived and who has it. The three forms that record a payment ask for it with the same names: the one of a customer
 *  (RecordPaymentForm), the one that an advertiser collects (HandOverForm) and the one of a cancelled order (LateGold). */
export default function ArrivedGold({ value, onChange, hint }: ArrivedGoldProps) {
  return FIELDS.map(({ label, name, ...limits }) => (
    <Field key={name} label={label} required hint={name === 'amount' ? hint : undefined}>
      {(control) => (
        <input {...control} {...limits} name={name} required className="input w-full" value={value[name]} onChange={(e) => onChange({ ...value, [name]: e.target.value })} />
      )}
    </Field>
  ))
}
