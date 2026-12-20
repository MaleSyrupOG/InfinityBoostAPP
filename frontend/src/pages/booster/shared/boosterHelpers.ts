export { BOOST_STEPS } from '../../../utils/boostSteps'

export function formatGold(amount: number): string {
  if (amount === 0) return 'TBD'
  return amount.toLocaleString() + 'g'
}

export function formatDate(dateString: string): string {
  return new Date(dateString).toLocaleDateString('en-US', {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

export const ROLE_DISPLAY: Record<string, string> = {
  tank: 'Tank',
  healer: 'Healer',
  dps: 'DPS',
  mdps: 'Melee DPS',
  rdps: 'Ranged DPS',
  lead: 'Lead',
}

export function getStatusColor(status: string): string {
  switch (status) {
    case 'pending': return 'bg-yellow-500/20 text-yellow-400'
    case 'confirmed': return 'bg-blue-500/20 text-blue-400'
    case 'rolling': return 'bg-purple-500/20 text-purple-400 animate-pulse'
    case 'in_progress': return 'bg-orange-500/20 text-orange-400'
    case 'completed': return 'bg-green-500/20 text-green-400'
    case 'cancelled': return 'bg-red-500/20 text-red-400'
    default: return 'bg-gray-500/20 text-gray-400'
  }
}
