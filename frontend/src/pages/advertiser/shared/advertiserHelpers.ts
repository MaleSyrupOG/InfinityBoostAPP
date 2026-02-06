export function formatGold(amount: number): string {
  return amount.toLocaleString() + 'g'
}

export function formatDate(dateStr: string): string {
  return new Date(dateStr).toLocaleDateString('en-US', {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit'
  })
}

export function getStatusColor(status: string): string {
  switch (status) {
    case 'pending': return 'bg-yellow-500/20 text-yellow-400'
    case 'confirmed': return 'bg-blue-500/20 text-blue-400'
    case 'rolling': return 'bg-purple-500/20 text-purple-400'
    case 'in_progress': return 'bg-cyan-500/20 text-cyan-400'
    case 'completed': return 'bg-green-500/20 text-green-400'
    case 'cancelled': return 'bg-red-500/20 text-red-400'
    default: return 'bg-gray-500/20 text-gray-400'
  }
}
