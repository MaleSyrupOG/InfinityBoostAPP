import type { Order, OrderBooster } from '../services/api'
import type { Team } from './team'

export function isCurrentBooster(booster: OrderBooster) {
  return !['declined', 'reassigned'].includes(booster.status.toLowerCase())
}

export function canReassignBooster(order: Order) {
  return !(order.required_boosters > 1) && !!order.booster_id && ['pending', 'confirmed', 'rolling', 'in_progress'].includes(order.status)
}

export function orderTeam(order: Order): Team {
  return { boosters: order.required_boosters || 1, roles: order.role_template_override }
}

/** As the API: the boosters needed can change until somebody has the order. A seat has the ones of its run. */
export function canChangeTeam(order: Order) {
  return ['pending', 'confirmed'].includes(order.status) && !order.seat && !order.booster_id && !order.roll_winner_id
    && !order.order_boosters?.some(isCurrentBooster)
}
