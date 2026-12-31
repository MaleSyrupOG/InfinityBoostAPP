import { useState } from 'react'
import type { Order } from '../../services/api'
import { StillToChoose } from '../../components/Choice'
import BlockTitle from '../../components/ui/BlockTitle'
import TeamFields, { missingOfTeam } from '../../components/admin/TeamFields'
import { teamToSave, type Team } from '../../utils/team'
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
      aria-label="Change Boosters Needed"
      className="card p-4 sm:p-6 space-y-4"
      onSubmit={(e) => {
        e.preventDefault()
        onSave(teamToSave(team))
      }}
    >
      <div>
        <BlockTitle>Change Boosters Needed</BlockTitle>
        <p className="text-sm text-gray-300">They can change until somebody has the order. Each booster gets an equal share.</p>
      </div>
      <TeamFields value={team} onChange={setTeam} />
      <StillToChoose names={[missingOfTeam(team)]} />
      <div className="flex gap-2">
        <button
          type="button"
          onClick={onClose}
          className="btn-secondary text-sm"
        >
          Cancel
        </button>
        <button
          type="submit"
          disabled={isPending || !!missingOfTeam(team)}
          className="btn-primary text-sm"
        >
          {isPending ? 'Saving...' : 'Save'}
        </button>
      </div>
    </form>
  )
}
