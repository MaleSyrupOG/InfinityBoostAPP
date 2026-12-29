import type { SelectHTMLAttributes } from 'react'
import { useClasses } from '../hooks/useClasses'
import { nameOfKey } from '../utils/wow-constants'

type ClassSelectProps = Omit<SelectHTMLAttributes<HTMLSelectElement>, 'onChange' | 'children' | 'value'> & {
  value: string
  onChange: (key: string) => void
}

/** A class of the game, by its key. The one that is chosen is there also while the list has not come. */
export default function ClassSelect({ value, onChange, ...select }: ClassSelectProps) {
  const classes = useClasses()
  return (
    <select {...select} value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">Select class...</option>
      {value && !classes.some(({ key }) => key === value) && <option value={value}>{nameOfKey(value)}</option>}
      {classes.map(({ key, name }) => <option key={key} value={key}>{name}</option>)}
    </select>
  )
}
