import { Minus, Plus } from 'lucide-react'
import Field from '../ui/Field'
import { GAME_ROLES } from '../../utils/wow-constants'
import { MAX_BOOSTERS, rolesTotal, teamProblem, type Team } from '../../utils/team'

interface TeamFieldsProps {
  value: Team
  onChange: (team: Team) => void
}

/** What the line over the button of its form says while the team cannot be saved. */
export const missingOfTeam = (team: Team) => !!teamProblem(team) && (team.boosters >= 1 && team.boosters <= MAX_BOOSTERS ? 'Roles' : 'Boosters Needed')

const STEP = 'w-7 h-7 max-md:w-11 max-md:h-11 rounded bg-wow-accent text-gray-300 not-disabled:hover:text-white flex items-center justify-center transition-colors disabled:opacity-40'

/** How many boosters are needed and, from two, which roles if somebody wants to fix them. */
export default function TeamFields({ value, onChange }: TeamFieldsProps) {
  return (
    <div className="space-y-3">
      <Field label="Boosters Needed" required hint="1 = solo, 5 = a full team for a dungeon, the leader included">
        {(control) => (
          <input
            {...control}
            type="number"
            className="input w-full"
            min={1}
            max={MAX_BOOSTERS}
            required
            value={value.boosters || ''}
            onChange={(e) => onChange({ ...value, boosters: parseInt(e.target.value) || 0 })}
          />
        )}
      </Field>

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
                <button type="button" aria-label={`Remove ${label}`} disabled={places === 0} onClick={() => setRole(role, places - 1)} className={STEP}><Minus size={14} /></button>
                <output className="w-6 text-center text-sm font-mono">{places}</output>
                <button type="button" aria-label={`Add ${label}`} disabled={places === MAX_BOOSTERS} onClick={() => setRole(role, places + 1)} className={STEP}><Plus size={14} /></button>
              </div>
            </div>
          )
        })}
      </div>
      <p className="text-xs text-gray-400">
        {value.roles ? 'The leader takes one of these places.' : 'Without roles, any combination is valid.'}
      </p>
    </div>
  )
}
