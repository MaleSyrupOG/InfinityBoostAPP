import { OrderBooster } from '../services/api'
import { isCurrentBooster } from '../utils/orderBoosters'
import { GAME_ROLE_LABELS } from '../utils/wow-constants'
import { orderStatus } from '../utils/status'

interface GroupCompositionProps {
  orderBoosters: OrderBooster[]
  requiredBoosters: number
  /** Fallback booster name for legacy single-booster orders with no OrderBooster records */
  fallbackBoosterName?: string | null
}

const ROLE_STYLES: Record<string, { label: string; bg: string; text: string }> = {
  tank: { label: GAME_ROLE_LABELS.tank, bg: 'bg-blue-500/20', text: 'text-blue-400' },
  healer: { label: GAME_ROLE_LABELS.healer, bg: 'bg-green-500/20', text: 'text-green-400' },
  mdps: { label: GAME_ROLE_LABELS.mdps, bg: 'bg-red-500/20', text: 'text-red-400' },
  rdps: { label: GAME_ROLE_LABELS.rdps, bg: 'bg-orange-500/20', text: 'text-orange-400' },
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
          {orderStatus(lower).label}
        </span>
      )
  }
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

/** Who does an order alone, on the pages of the boosters. A team is TeamPanel, and the admins read OrderBoosters. */
export default function GroupComposition({
  orderBoosters,
  requiredBoosters,
  fallbackBoosterName,
}: GroupCompositionProps) {
  const slots = buildSlots(orderBoosters, requiredBoosters, fallbackBoosterName)

  return (
    <div className="mt-4">
      <h3 className="text-base font-bold mb-2">Booster</h3>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        {slots.map((slot) =>
          slot.type === 'filled' ? (
            <FilledSlot
              key={slot.booster?.id ?? `fallback-${slot.slotNumber}`}
              slot={slot}
            />
          ) : (
            <EmptySlot key={`empty-${slot.slotNumber}`} slotNumber={slot.slotNumber} />
          )
        )}
      </div>
    </div>
  )
}

function FilledSlot({ slot }: { slot: SlotData }) {
  const booster = slot.booster
  const displayName = booster?.booster_discord_username ?? slot.fallbackName ?? 'Unknown Booster'
  // The API calls whoever does an order alone its leader too, and they lead nobody.
  const played = booster?.role === 'lead' ? booster.plays : booster?.role
  const role = played ? getRoleStyle(played) : null
  const status = booster?.status ?? 'active'

  return (
    <div className="bg-gray-800 border border-gray-700 rounded-lg p-3 flex flex-col gap-2">
      <div className="flex items-center justify-between gap-2">
        <span className="text-sm font-medium text-white truncate" title={displayName}>
          {displayName}
        </span>
        {role && (
          <span className={`text-xs px-2 py-0.5 rounded shrink-0 ${role.bg} ${role.text} font-medium`}>
            {role.label}
          </span>
        )}
      </div>
      <div className="flex items-center justify-between">
        <StatusIndicator status={status} />
      </div>
    </div>
  )
}

function EmptySlot({ slotNumber }: { slotNumber: number }) {
  return (
    <div className="border-2 border-dashed border-gray-700 rounded-lg p-3 flex flex-col gap-2 opacity-60">
      <span className="text-sm font-medium text-gray-500">Slot {slotNumber}</span>
      <span className="text-xs text-gray-500">Waiting for invite...</span>
    </div>
  )
}
