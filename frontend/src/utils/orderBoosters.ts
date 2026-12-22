import type { Order, OrderBooster } from '../services/api'

export function isCurrentBooster(booster: OrderBooster) {
  return !['declined', 'reassigned'].includes(booster.status.toLowerCase())
}

export function canReassignBooster(order: Order) {
  return !(order.required_boosters > 1) && !!order.booster_id && ['confirmed', 'rolling', 'in_progress'].includes(order.status)
}
