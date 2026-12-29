import { useId } from 'react'
import { GAME_ROLES } from '../../utils/wow-constants'
import { MAX_BOOSTERS, rolesTotal, teamProblem, type Team } from '../../utils/team'

interface TeamFieldsProps {
  value: Team
  onChange: (team: Team) => void
}

const STEP = 'w-6 h-6 rounded bg-gray-700 hover:bg-gray-600 text-gray-300 flex items-center justify-center text-xs transition-colors'

/** How many boosters are needed and, from two, which roles if somebody wants to fix them. */
export default function TeamFields({ value, onChange }: TeamFieldsProps) {
  const id = useId()

  return (
    <div className="space-y-3">
      <div>
        <label htmlFor={id} className="block text-sm mb-1">Boosters needed</label>
        <input
          id={id}
          type="number"
          className="input w-full"
          min={1}
          max={MAX_BOOSTERS}
          required
          value={value.boosters || ''}
          onChange={(e) => onChange({ ...value, boosters: parseInt(e.target.value) || 0 })}
        />
        <p className="text-xs text-gray-500 mt-1">1 = solo, 5 = a full team for a dungeon, the leader included</p>
      </div>

      {value.boosters > 1 && <RolePlaces value={value} onChange={onChange} />}
    </div>
  )
}

/** How many of each role, if somebody wants to fix them. */
export function RolePlaces({ value, onChange }: TeamFieldsProps) {
  const total = rolesTotal(value.roles)
  const isFull = !teamProblem(value)

  const setRole = (role: string, places: number) => {
    const roles = Object.fromEntries(Object.entries({ ...value.roles, [role]: places }).filter(([, count]) => count > 0))
    onChange({ ...value, roles: Object.keys(roles).length > 0 ? roles : null })
  }

  return (
    <div role="group" aria-label="Roles" className="border border-gray-700 rounded-lg p-3 space-y-3">
      <div className="flex items-center justify-between text-sm">
        <span className="text-gray-400">Roles (optional)</span>
        {value.roles && (
          <span className={`font-medium ${isFull ? 'text-green-400' : 'text-red-400'}`}>{total} of {value.boosters}</span>
        )}
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        {GAME_ROLES.map(({ value: role, label }) => {
          const places = value.roles?.[role] ?? 0
          return (
            <div key={role} className="flex items-center justify-between bg-wow-accent/40 rounded-lg px-3 py-2">
              <span className="text-sm">{label}</span>
              <div className="flex items-center gap-1">
                <button type="button" aria-label={`Remove ${label}`} disabled={places === 0} onClick={() => setRole(role, places - 1)} className={`${STEP} disabled:opacity-40`}>-</button>
                <output className="w-6 text-center text-sm font-mono">{places}</output>
                <button type="button" aria-label={`Add ${label}`} disabled={places === MAX_BOOSTERS} onClick={() => setRole(role, places + 1)} className={`${STEP} disabled:opacity-40`}>+</button>
              </div>
            </div>
          )
        })}
      </div>
      <p className="text-xs text-gray-500">
        {value.roles ? 'The leader takes one of these places.' : 'Without roles, any combination is valid.'}
      </p>
    </div>
  )
}
