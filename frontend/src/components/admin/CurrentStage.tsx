import type { Order } from '../../services/api'
import { BOOST_STEPS } from '../../utils/boostSteps'

export default function CurrentStage({ order }: { order: Order }) {
  if (order.status !== 'in_progress') return null
  const stage = BOOST_STEPS.find(step => step.value === (order.current_step ?? 'waiting'))
  if (!stage) return null
  return (
    <span role="status" aria-label="Current stage" className="rounded bg-wow-gold/10 px-2.5 py-1 text-sm font-medium text-wow-gold">
      Current stage · {stage.label}
    </span>
  )
}
