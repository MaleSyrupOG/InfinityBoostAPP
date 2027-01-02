import { useId } from 'react'
import ClassSelect from '../ClassSelect'
import { useClasses } from '../../hooks/useClasses'
import { GAME_ROLE_LABELS, nameOfKey } from '../../utils/wow-constants'

export interface Plays {
  character_class: string
  spec: string
}

/** What somebody plays in a run. The role comes from the specialization, so nobody says it. */
export default function ClassAndSpec({ value, onChange }: { value: Plays; onChange: (plays: Plays) => void }) {
  const id = useId()
  const specs = useClasses().find(({ key }) => key === value.character_class)?.specs ?? []
  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
      <div className="min-w-0">
        <label htmlFor={`${id}-class`} className="block text-sm mb-1">Class</label>
        <ClassSelect id={`${id}-class`} className="select" value={value.character_class} onChange={(key) => onChange({ character_class: key, spec: '' })} required />
      </div>
      <div className="min-w-0">
        <label htmlFor={`${id}-spec`} className="block text-sm mb-1">Specialization</label>
        <select id={`${id}-spec`} className="select" value={value.spec} onChange={(e) => onChange({ ...value, spec: e.target.value })} required>
          <option value="">Choose one</option>
          {value.spec && !specs.some(({ key }) => key === value.spec) && <option value={value.spec}>{nameOfKey(value.spec)}</option>}
          {specs.map(({ key, name, role }) => <option key={key} value={key}>{name} · {GAME_ROLE_LABELS[role]}</option>)}
        </select>
      </div>
    </div>
  )
}
