import { Users } from 'lucide-react'
import { rolesText } from '../utils/team'

interface TeamNoticeProps {
  boosters: number
  roles?: Record<string, number> | null
  className?: string
}

/** Tells a customer, before they pay, that a team does it and that the price is for all of it. */
export default function TeamNotice({ boosters, roles, className = '' }: TeamNoticeProps) {
  if (!(boosters > 1)) return null
  const list = rolesText(roles)
  return (
    <div className={`flex items-start gap-2 text-purple-400 ${className}`}>
      <Users className="w-4 h-4 mt-0.5 flex-shrink-0" aria-hidden="true" />
      <div>
        <div className="font-medium">Team of {boosters} · price for the whole team</div>
        {list && <div className="text-gray-400">{list}</div>}
      </div>
    </div>
  )
}
