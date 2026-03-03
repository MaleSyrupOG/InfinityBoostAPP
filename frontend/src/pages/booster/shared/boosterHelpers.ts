export const BOOST_STEPS = [
  { value: 'waiting', label: 'Waiting to Start', icon: '\u23F3', description: 'Order received, preparing to begin' },
  { value: 'preparing', label: 'Preparing', icon: '\u2699\uFE0F', description: 'Getting character/account ready' },
  { value: 'in_progress', label: 'In Progress', icon: '\uD83C\uDFAE', description: 'Actively working on the boost' },
  { value: 'final_stage', label: 'Final Stage', icon: '\uD83C\uDFC1', description: 'Almost done, finishing up objectives' },
  { value: 'wrapping_up', label: 'Wrapping Up', icon: '\u2728', description: 'Final checks and cleanup' },
  { value: 'waiting_completion', label: 'Waiting for Completion', icon: '\u2705', description: 'Ready for admin to mark complete' },
  { value: 'completed', label: 'Completed', icon: '\uD83C\uDFC6', description: 'Boost finished successfully' },
]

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
