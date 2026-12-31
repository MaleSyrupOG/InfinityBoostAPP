import type { Region } from '../types/region'
import { REGIONS, REGION_LABELS } from '../types/region'
import { say } from '../utils/applications'

export type Faction = 'alliance' | 'horde'

interface Option<T extends string> {
  value: T
  label: string
  className?: string
}

export const FACTIONS: Option<Faction>[] = [
  { value: 'alliance', label: 'Alliance', className: 'text-blue-400' }, { value: 'horde', label: 'Horde', className: 'text-red-400' },
]
export const regionOptions = (regions: Region[] = REGIONS): Option<Region>[] => regions.map((value) => ({ value, label: REGION_LABELS[value] }))

interface ChoiceProps<T extends string> {
  id: string
  name: string
  options: Option<T>[]
  /** Empty until they choose one. */
  value: T | ''
  onChange: (value: T) => void
  error?: string
}

/** Something of an order that has to be asked for, with nothing chosen for whoever reads it: who receives the gold, and who can invite them in
 *  the game, depend on their region and their faction. */
export default function Choice<T extends string>({ id, name, options, value, onChange, error }: ChoiceProps<T>) {
  return (
    <fieldset id={id} tabIndex={-1} aria-required="true" aria-invalid={!!error} aria-describedby={error ? `error-${id}` : undefined}>
      <legend className="block text-sm font-medium mb-1">
        {name} <span className="text-red-400">*</span>
      </legend>
      <div className="flex flex-wrap gap-x-4">
        {options.map((option) => (
          <label key={option.value} className="flex items-center space-x-2 cursor-pointer min-h-[44px]">
            <input
              type="radio"
              name={id}
              value={option.value}
              checked={value === option.value}
              onChange={() => onChange(option.value)}
              className="accent-wow-gold w-5 h-5"
            />
            <span className={option.className}>{option.label}</span>
          </label>
        ))}
      </div>
      {error && (
        <span id={`error-${id}`} className="text-red-400 text-xs mt-1 flex items-center gap-1" role="alert">
          <span aria-hidden="true">⚠</span> {error}
        </span>
      )}
    </fieldset>
  )
}

/** What a form waits for, which its button cannot say. What is chosen already comes as false. The bot has the same words. */
export function StillToChoose({ names, id }: { names: (string | false)[]; id?: string }) {
  const left = names.filter(Boolean)
  return left.length > 0 && <p id={id} className="text-sm text-yellow-400">{say('left', { names: left.join(', ') })}</p>
}
