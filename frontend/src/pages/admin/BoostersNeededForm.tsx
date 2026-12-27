import { useState } from 'react'
import type { Order } from '../../services/api'
import TeamFields from '../../components/admin/TeamFields'
import { teamProblem, teamToSave, type Team } from '../../utils/team'
import { orderTeam } from '../../utils/orderBoosters'

interface BoostersNeededFormProps {
  order: Order
  isPending: boolean
  onSave: (team: Team) => void
  onClose: () => void
}

export default function BoostersNeededForm({ order, isPending, onSave, onClose }: BoostersNeededFormProps) {
  const [team, setTeam] = useState(() => orderTeam(order))

  return (
    <form
      aria-label="Boosters needed"
      className="card p-5 space-y-4"
      onSubmit={(e) => {
        e.preventDefault()
        onSave(teamToSave(team))
      }}
    >
      <div>
        <h2 className="text-sm font-semibold text-gray-400 uppercase tracking-wider">Boosters Needed</h2>
        <p className="text-xs text-gray-500 mt-1">They can change until somebody has the order. Each booster gets an equal share.</p>
      </div>
      <TeamFields value={team} onChange={setTeam} />
      <div className="flex gap-2">
        <button
          type="button"
          onClick={onClose}
          className="text-sm bg-gray-600 hover:bg-gray-700 px-4 py-2 rounded font-medium transition-colors"
        >
          Cancel
        </button>
        <button
          type="submit"
          disabled={isPending || !!teamProblem(team)}
          className="text-sm bg-purple-600 hover:bg-purple-700 px-4 py-2 rounded font-medium disabled:opacity-50 transition-colors"
        >
          {isPending ? 'Saving...' : 'Save'}
        </button>
      </div>
    </form>
  )
}
