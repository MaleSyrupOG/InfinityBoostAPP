import type { ReactNode } from 'react'
import { TIER_COLORS } from '../utils/status'

interface TierRow {
  tier: string
  name: string
  commission: string
  needs: ReactNode
  isTheirs?: boolean
}

/** What each tier of a program gives and asks for: the affiliates have one program, and the advertisers another. */
export default function TierTable({ name, tiers }: { name: string; tiers: TierRow[] }) {
  return (
    <table aria-label={name} className="w-full text-sm">
      <thead>
        <tr className="border-b border-gray-700 text-gray-400 text-left">
          <th className="py-2 pr-3 font-medium">Tier</th>
          <th className="py-2 pr-3 font-medium">Commission</th>
          <th className="py-2 font-medium">Requirements</th>
        </tr>
      </thead>
      <tbody>
        {tiers.map(({ tier, name: called, commission, needs, isTheirs }) => (
          <tr key={tier} className={`border-b border-gray-800 last:border-0 align-top ${isTheirs ? 'bg-wow-gold/10' : ''}`}>
            <td className={`py-3 pr-3 font-bold ${TIER_COLORS[tier]?.split(' ')[1] ?? ''}`}>
              {called}
              {isTheirs && <span className="block text-xs font-normal text-wow-gold">Your tier</span>}
            </td>
            <td className="py-3 pr-3 text-wow-gold font-bold">{commission}</td>
            <td className="py-3 text-gray-300">{needs}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}
