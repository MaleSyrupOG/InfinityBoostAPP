import { formatGold } from '../utils/format'
import { OrderBooster } from '../services/api'
import { isCurrentBooster } from '../utils/orderBoosters'
import { GAME_ROLE_LABELS } from '../utils/wow-constants'
import { orderStatus } from '../utils/status'
import StatusBadge from './ui/StatusBadge'

interface GroupCompositionProps {
  orderBoosters: OrderBooster[]
  requiredBoosters: number
  assemblyStatus: string | null
  /** Fallback booster name for legacy single-booster orders with no OrderBooster records */
  fallbackBoosterName?: string | null
  /** Whether to show payout amounts (admin-only, never for customers) */
  showPayouts?: boolean
}

const ROLE_STYLES: Record<string, { label: string; bg: string; text: string }> = {
  lead: { label: 'Leader', bg: 'bg-yellow-500/20', text: 'text-yellow-400' },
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

/** How far the team is, by the name and the colour of the badge of the order. */
function AssemblyHeader({ status, filled, total }: { status: string | null; filled: number; total: number }) {
  if (!status) return null

  return (
    <div className="flex items-center gap-3 mb-3 px-1">
      <StatusBadge kind="assembly" status={status} />
      {status === 'assembling' && (
        <>
          <div className="flex-1 h-1.5 bg-gray-700 rounded-full overflow-hidden">
            <div
              className="h-full bg-yellow-400 transition-all duration-300"
              style={{ width: `${total > 0 ? (filled / total) * 100 : 0}%` }}
            />
          </div>
          <span className="text-sm text-gray-400">{filled}/{total}</span>
        </>
      )}
    </div>
  )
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
}: GroupCompositionProps) {
  const slots = buildSlots(orderBoosters, requiredBoosters, fallbackBoosterName)
  const isTeam = requiredBoosters > 1
  const filledCount = slots.filter((s) => s.type === 'filled' && s.booster?.status !== 'invited').length

  // Determine grid columns based on slot count
  const gridClass =
    slots.length <= 2
      ? 'grid-cols-1 sm:grid-cols-2'
      : 'grid-cols-1 sm:grid-cols-2 lg:grid-cols-4'

  return (
    <div className="mt-4">
      <h3 className="text-base font-bold mb-2">{isTeam ? 'Team' : 'Booster'}</h3>
      <AssemblyHeader status={assemblyStatus} filled={filledCount} total={requiredBoosters} />
      <div className={`grid ${gridClass} gap-3`}>
        {slots.map((slot) =>
          slot.type === 'filled' ? (
            <FilledSlot
              key={slot.booster?.id ?? `fallback-${slot.slotNumber}`}
              slot={slot}
              isTeam={isTeam}
              showPayouts={showPayouts}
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
  isTeam,
  showPayouts,
}: {
  slot: SlotData
  isTeam: boolean
  showPayouts: boolean
}) {
  const booster = slot.booster
  const displayName = booster?.booster_discord_username ?? slot.fallbackName ?? 'Unknown Booster'
  // The API calls whoever does an order alone its leader too, and they lead nobody.
  const played = booster?.role === 'lead' && !isTeam ? booster.plays : booster?.role
  const role = played ? getRoleStyle(played) : null
  const status = booster?.status ?? 'active'
  const leadPlays = isTeam && booster?.role === 'lead' && booster.plays

  return (
    <div className="bg-gray-800 border border-gray-700 rounded-lg p-3 flex flex-col gap-2">
      <div className="flex items-center justify-between gap-2">
        <span className="text-sm font-medium text-white truncate" title={displayName}>
          {displayName}
        </span>
        {role && (
          <span className={`text-xs px-2 py-0.5 rounded shrink-0 ${role.bg} ${role.text} font-medium`}>
            {role.label}{leadPlays && ` · ${GAME_ROLE_LABELS[leadPlays]}`}
          </span>
        )}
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
      <span className="text-xs text-gray-500">Waiting for invite...</span>
    </div>
  )
}
