import { OrderBooster } from '../services/api'
import { isCurrentBooster } from '../utils/orderBoosters'

interface GroupCompositionProps {
  orderBoosters: OrderBooster[]
  requiredBoosters: number
  assemblyStatus: string | null
  /** Fallback booster name for legacy single-booster orders with no OrderBooster records */
  fallbackBoosterName?: string | null
  /** Whether to show payout amounts (admin-only, never for customers) */
  showPayouts?: boolean
  /** Admin callback to remove a booster from the group (only during assembling/ready) */
  onRemoveBooster?: (boosterId: string, boosterName: string) => void
}

const ROLE_STYLES: Record<string, { label: string; bg: string; text: string }> = {
  lead: { label: 'Lead', bg: 'bg-yellow-500/20', text: 'text-yellow-400' },
  tank: { label: 'Tank', bg: 'bg-blue-500/20', text: 'text-blue-400' },
  healer: { label: 'Healer', bg: 'bg-green-500/20', text: 'text-green-400' },
  mdps: { label: 'MDPS', bg: 'bg-red-500/20', text: 'text-red-400' },
  rdps: { label: 'RDPS', bg: 'bg-orange-500/20', text: 'text-orange-400' },
}

function getRoleStyle(role: string) {
  return ROLE_STYLES[role.toLowerCase()] ?? { label: role, bg: 'bg-gray-500/20', text: 'text-gray-400' }
}

function StatusIndicator({ status }: { status: string }) {
  const lower = status.toLowerCase()
  switch (lower) {
    case 'invited':
      return (
        <span className="flex items-center gap-1.5 text-xs text-yellow-400">
          <span className="inline-block w-2 h-2 rounded-full bg-yellow-400 animate-pulse" />
          Invited
        </span>
      )
    case 'accepted':
      return (
        <span className="flex items-center gap-1.5 text-xs text-green-400">
          <svg className="w-3 h-3" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={3}>
            <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
          </svg>
          Accepted
        </span>
      )
    case 'active':
      return (
        <span className="flex items-center gap-1.5 text-xs text-green-400">
          <span className="inline-block w-2 h-2 rounded-full bg-green-400" />
          Active
        </span>
      )
    case 'completed':
      return (
        <span className="flex items-center gap-1.5 text-xs text-gray-400">
          <svg className="w-3 h-3" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={3}>
            <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
          </svg>
          Completed
        </span>
      )
    case 'declined':
      return (
        <span className="flex items-center gap-1.5 text-xs text-red-400">
          <svg className="w-3 h-3" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={3}>
            <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
          </svg>
          Declined
        </span>
      )
    default:
      return (
        <span className="flex items-center gap-1.5 text-xs text-gray-500">
          <span className="inline-block w-2 h-2 rounded-full bg-gray-500" />
          {status}
        </span>
      )
  }
}

function AssemblyHeader({ status, filled, total }: { status: string | null; filled: number; total: number }) {
  if (!status) return null

  const lower = status.toLowerCase()
  switch (lower) {
    case 'assembling':
      return (
        <div className="flex items-center justify-between mb-3 px-1">
          <span className="text-sm font-medium text-yellow-400">
            Assembling Group: {filled}/{total}
          </span>
          <div className="flex-1 mx-3 h-1.5 bg-gray-700 rounded-full overflow-hidden">
            <div
              className="h-full bg-yellow-400 transition-all duration-300"
              style={{ width: `${total > 0 ? (filled / total) * 100 : 0}%` }}
            />
          </div>
        </div>
      )
    case 'ready':
      return (
        <div className="flex items-center gap-2 mb-3 px-1">
          <span className="inline-block w-2 h-2 rounded-full bg-green-400" />
          <span className="text-sm font-medium text-green-400">Group Ready</span>
        </div>
      )
    case 'in_progress':
      return (
        <div className="flex items-center gap-2 mb-3 px-1">
          <span className="inline-block w-2 h-2 rounded-full bg-blue-400 animate-pulse" />
          <span className="text-sm font-medium text-blue-400">In Progress</span>
        </div>
      )
    case 'completed':
      return (
        <div className="flex items-center gap-2 mb-3 px-1">
          <svg className="w-4 h-4 text-gray-400" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
            <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
          </svg>
          <span className="text-sm font-medium text-gray-400">Completed</span>
        </div>
      )
    default:
      return null
  }
}

function formatGold(amount: number): string {
  return amount.toLocaleString() + 'g'
}

interface SlotData {
  type: 'filled' | 'empty'
  booster?: OrderBooster
  fallbackName?: string
  slotNumber: number
}

function buildSlots(
  orderBoosters: OrderBooster[],
  requiredBoosters: number,
  fallbackBoosterName: string | null | undefined
): SlotData[] {
  const activeBoosters = orderBoosters.filter(isCurrentBooster)

  // If no active OrderBooster records, but we have a fallback name, render single slot
  if (activeBoosters.length === 0 && fallbackBoosterName) {
    return [{ type: 'filled', fallbackName: fallbackBoosterName, slotNumber: 1 }]
  }

  // If more active boosters than required (edge case), show all without empty slots
  if (activeBoosters.length >= requiredBoosters) {
    return activeBoosters.map((b, i) => ({
      type: 'filled' as const,
      booster: b,
      slotNumber: i + 1,
    }))
  }

  // Build filled slots then empty slots
  const slots: SlotData[] = activeBoosters.map((b, i) => ({
    type: 'filled' as const,
    booster: b,
    slotNumber: i + 1,
  }))

  for (let i = activeBoosters.length; i < requiredBoosters; i++) {
    slots.push({ type: 'empty', slotNumber: i + 1 })
  }

  return slots
}

export default function GroupComposition({
  orderBoosters,
  requiredBoosters,
  assemblyStatus,
  fallbackBoosterName,
  showPayouts = false,
  onRemoveBooster,
}: GroupCompositionProps) {
  const slots = buildSlots(orderBoosters, requiredBoosters, fallbackBoosterName)
  const filledCount = slots.filter((s) => s.type === 'filled' && s.booster?.status !== 'invited').length

  // Determine grid columns based on slot count
  const gridClass =
    slots.length <= 2
      ? 'grid-cols-1 sm:grid-cols-2'
      : 'grid-cols-1 sm:grid-cols-2 lg:grid-cols-4'

  return (
    <div className="mt-4">
      <h3 className="text-base font-bold mb-2">Group Composition</h3>
      <AssemblyHeader status={assemblyStatus} filled={filledCount} total={requiredBoosters} />
      <div className={`grid ${gridClass} gap-3`}>
        {slots.map((slot) =>
          slot.type === 'filled' ? (
            <FilledSlot
              key={slot.booster?.id ?? `fallback-${slot.slotNumber}`}
              slot={slot}
              showPayouts={showPayouts}
              onRemoveBooster={onRemoveBooster}
            />
          ) : (
            <EmptySlot key={`empty-${slot.slotNumber}`} slotNumber={slot.slotNumber} />
          )
        )}
      </div>
    </div>
  )
}

function FilledSlot({
  slot,
  showPayouts,
  onRemoveBooster,
}: {
  slot: SlotData
  showPayouts: boolean
  onRemoveBooster?: (boosterId: string, boosterName: string) => void
}) {
  const booster = slot.booster
  const displayName = booster?.booster_discord_username ?? slot.fallbackName ?? 'Unknown Booster'
  const role = booster?.role ? getRoleStyle(booster.role) : null
  const status = booster?.status ?? 'active'
  const isLead = booster?.role?.toLowerCase() === 'lead'

  return (
    <div className="bg-gray-800 border border-gray-700 rounded-lg p-3 flex flex-col gap-2">
      <div className="flex items-center justify-between">
        <span className="text-sm font-medium text-white truncate" title={displayName}>
          {displayName}
        </span>
        <div className="flex items-center gap-1.5">
          {role && (
            <span className={`text-xs px-2 py-0.5 rounded ${role.bg} ${role.text} font-medium`}>
              {role.label}
            </span>
          )}
          {onRemoveBooster && booster && !isLead && (
            <button
              onClick={() => onRemoveBooster(booster.booster_id, displayName)}
              className="text-red-400 hover:text-red-300 text-xs p-0.5 rounded hover:bg-red-500/10 transition-colors"
              title="Remove from group"
            >
              <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
              </svg>
            </button>
          )}
        </div>
      </div>
      <div className="flex items-center justify-between">
        <StatusIndicator status={status} />
        {showPayouts && booster?.payout_amount != null && (
          <span className="text-xs text-wow-gold font-medium">
            {formatGold(booster.payout_amount)}
          </span>
        )}
      </div>
    </div>
  )
}

function EmptySlot({ slotNumber }: { slotNumber: number }) {
  return (
    <div className="border-2 border-dashed border-gray-700 rounded-lg p-3 flex flex-col gap-2 opacity-60">
      <span className="text-sm font-medium text-gray-500">Slot {slotNumber}</span>
      <span className="text-xs text-gray-600">Waiting for invite...</span>
    </div>
  )
}
