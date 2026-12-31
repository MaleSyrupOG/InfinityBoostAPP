import { BOOST_STEPS } from '../utils/boostSteps'
import { customerStatus, orderStatus, type StatusAudience } from '../utils/status'
import type { Order, OrderTransitionHistory } from '../services/api'
import { formatLocalTime } from '../utils/orderTime'

interface ProgressStage {
  key: string
  label: string
  isCompleted: boolean
  isCurrent: boolean
  timestamp: string | null
}

type Stage = { key: string; label: string; matchStatus?: string; matchStep?: string }

/** The staff reads the names of the queue, and the first stage as they read it next to the number of the order (CurrentStage). */
const stagesFor = (audience: StatusAudience): Stage[] => [
  ...['pending', 'confirmed', 'rolling'].map((key) => ({ key, label: orderStatus(key, audience).label, matchStatus: key })),
  { key: 'assigned', label: audience === 'staff' ? BOOST_STEPS[0].label : 'Booster Assigned', matchStep: 'waiting' },
  ...BOOST_STEPS.slice(1, -1).map(({ value, label }) => ({ key: value, label, matchStep: value })),
  { key: 'completed', label: orderStatus('completed', audience).label, matchStatus: 'completed' },
]

/** A seat of a raid run is paid, and then it starts and ends with its run: nobody is assigned to it nor moves it from one stage to another. */
const seatStagesFor = (audience: StatusAudience): Stage[] => ['pending', 'confirmed', 'in_progress', 'completed'].map((key) => ({
  key, label: (audience === 'staff' ? orderStatus(key) : customerStatus({ status: key, total_gold: 1, seat: true })).label, matchStatus: key,
}))

// The API saves it for a change made in Discord when nobody wrote why, and an admin gets it as it is.
const FROM_DISCORD = 'Bot order update'

// Why an order was confirmed, if its gold did not say whose it was (payment_confirmation.py). Only the admins get it.
const WITHOUT_CODE = 'The gold came without the payment code'

/** Why it was cancelled, if somebody said it. */
export function whyCancelled(history: OrderTransitionHistory[]): string | null {
  const why = history.find((change) => change.transition_type === 'status' && change.to_value === 'cancelled')?.reason
  return why && why !== FROM_DISCORD ? why : null
}

/** A roll that ends, and a team that is built again, leave the order in confirmed too, and nobody pays it then (when_paid of the API). */
const isOnlyConfirmedAgain = ({ to_value, from_value }: OrderTransitionHistory) => to_value === 'confirmed' && !!from_value && from_value !== 'pending'

/** When it got there. An order that went back got there again: that one is its hour. The history goes from the oldest to the last. */
function getTimestamp(
  stage: Stage,
  history: OrderTransitionHistory[],
): string | null {
  return history.reduce<string | null>((at, record) => (
    record.to_value === (record.transition_type === 'status' ? stage.matchStatus : stage.matchStep) && !isOnlyConfirmedAgain(record) ? record.created_at : at
  ), null)
}

function buildStages(order: Order, history: OrderTransitionHistory[], audience: StatusAudience): ProgressStage[] {
  const hasRolling = history.some(
    (h) => h.transition_type === 'status' && h.to_value === 'rolling',
  )

  const filteredStages = order.seat ? seatStagesFor(audience) : stagesFor(audience).filter((s) => {
    if (s.key === 'rolling' && !hasRolling) return false
    return true
  })

  const isCancelled = order.status === 'cancelled'
  const isCompleted = order.status === 'completed'

  // Determine the current stage index
  let currentIndex = -1
  for (let i = filteredStages.length - 1; i >= 0; i--) {
    const stage = filteredStages[i]
    if (stage.matchStatus === order.status) {
      currentIndex = i
      break
    }
    if (stage.matchStep && order.status === 'in_progress') {
      if (stage.matchStep === order.current_step) {
        currentIndex = i
        break
      }
    }
  }

  // If status is in_progress but no step match, fall back to assigned stage
  if (currentIndex === -1 && order.status === 'in_progress') {
    currentIndex = filteredStages.findIndex((s) => s.key === 'assigned')
  }

  const completedIndex = filteredStages.findIndex((s) => s.key === 'completed')

  return filteredStages.map((stage, i) => {
    // The oldest orders have no history
    const timestamp = getTimestamp(stage, history) ?? (stage.key === 'completed' ? order.completed_at : null)
    return {
      key: stage.key,
      // Also once it goes on: nobody had to pay it
      label: stage.key === 'pending' && audience === 'customer' ? customerStatus({ status: 'pending', total_gold: order.total_gold }).label : stage.label,
      isCompleted: isCancelled
        ? false
        : isCompleted
          ? i <= completedIndex
          : i < currentIndex,
      isCurrent: !isCancelled && !isCompleted && i === currentIndex,
      timestamp,
    }
  })
}

interface OrderProgressTrackerProps {
  order: Order
  history: OrderTransitionHistory[]
  compact?: boolean
  /** Who reads it. The staff has other names for the same moments. */
  audience?: StatusAudience
}

export default function OrderProgressTracker({ order, history, compact, audience = 'customer' }: OrderProgressTrackerProps) {
  const stages = buildStages(order, history, audience)
  const isCancelled = order.status === 'cancelled'
  const hadNoCode = history.some((change) => change.to_value === 'confirmed' && change.reason === WITHOUT_CODE)

  if (isCancelled) {
    const why = whyCancelled(history)
    const at = history.find((change) => change.transition_type === 'status' && change.to_value === 'cancelled')?.created_at
    return (
      <div className="rounded-lg bg-red-900/20 border border-red-500/30 p-4 text-center">
        <span className="text-red-400 font-semibold">Order Cancelled</span>
        {at && <time dateTime={at + 'Z'} className="block text-xs text-gray-500">{formatLocalTime(at)}</time>}
        {why && <p className="text-sm text-gray-300 mt-1 break-words">Reason: {why}</p>}
      </div>
    )
  }

  if (compact) {
    return (
      <div role="list" className="space-y-2">
        {stages.map((stage) => (
          <div
            key={stage.key}
            role="listitem"
            aria-current={stage.isCurrent ? 'step' : undefined}
            className="flex items-center gap-3"
          >
            <div
              className={`w-3 h-3 rounded-full flex-shrink-0 ${
                stage.isCompleted
                  ? 'bg-wow-gold'
                  : stage.isCurrent
                    ? 'bg-wow-gold animate-pulse'
                    : 'bg-gray-600'
              }`}
            />
            <div className="flex-1 min-w-0">
              <span
                className={`text-sm ${
                  stage.isCompleted || stage.isCurrent ? 'text-white' : 'text-gray-500'
                }`}
              >
                {stage.label}
              </span>
              {stage.key === 'confirmed' && hadNoCode && <p className="text-xs text-yellow-400">{WITHOUT_CODE}</p>}
            </div>
            {stage.timestamp && (
              <time dateTime={stage.timestamp + 'Z'} className="text-xs text-gray-500 flex-shrink-0">
                {formatLocalTime(stage.timestamp)}
              </time>
            )}
          </div>
        ))}
      </div>
    )
  }

  return (
    <div role="list" className="flex flex-col md:flex-row items-start gap-1 md:gap-0 w-full">
      {stages.map((stage, i) => (
        <div
          key={stage.key}
          role="listitem"
          aria-current={stage.isCurrent ? 'step' : undefined}
          className="flex items-center gap-1 md:flex-1 md:flex-col md:gap-2"
        >
          <div className="flex items-center md:w-full">
            {/* Connector line (before) */}
            {i > 0 && (
              <div
                className={`hidden md:block flex-1 h-0.5 ${
                  stage.isCompleted || stage.isCurrent ? 'bg-wow-gold' : 'bg-gray-700'
                }`}
              />
            )}
            {/* Stage dot */}
            <div
              className={`w-4 h-4 rounded-full flex-shrink-0 border-2 ${
                stage.isCompleted
                  ? 'bg-wow-gold border-wow-gold'
                  : stage.isCurrent
                    ? 'bg-transparent border-wow-gold animate-pulse'
                    : 'bg-transparent border-gray-600'
              }`}
            />
            {/* Connector line (after) */}
            {i < stages.length - 1 && (
              <div
                className={`hidden md:block flex-1 h-0.5 ${
                  stage.isCompleted ? 'bg-wow-gold' : 'bg-gray-700'
                }`}
              />
            )}
          </div>
          <div className="md:text-center md:w-full">
            <div
              className={`text-xs font-medium leading-tight ${
                stage.isCompleted || stage.isCurrent ? 'text-white' : 'text-gray-500'
              }`}
            >
              {stage.label}
            </div>
            {stage.timestamp && (
              <time dateTime={stage.timestamp + 'Z'} className="text-[10px] text-gray-500 block">
                {formatLocalTime(stage.timestamp)}
              </time>
            )}
          </div>
        </div>
      ))}
    </div>
  )
}
