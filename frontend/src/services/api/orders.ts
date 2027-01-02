import type { SeatOfOrder } from './raids'
import { api, type AskedOfTheApi } from './client'
import type { GameRole } from '../../utils/wow-constants'

export interface OrderBooster {
  id: string
  order_id: string
  booster_id: string
  role: 'lead' | 'tank' | 'healer' | 'mdps' | 'rdps'
  /** What they play. `role` is "lead" for the leader. Null: from before the roll asked for it. */
  plays: GameRole | null
  status: 'invited' | 'accepted' | 'active' | 'completed' | 'declined' | 'reassigned'
  payout_amount: number | null
  payment_status: 'unpaid' | 'paid'
  booster_discord_username: string | null
  booster_discord_avatar: string | null
  invited_at: string
  accepted_at: string | null
  completed_at: string | null
  invitation_expires_at: string | null
}

export interface Refund {
  status: 'pending' | 'awaiting_confirmation' | 'expired' | 'refunded'
  amount: number
  sent_at: string | null
  expires_at: string | null
  confirmed_at: string | null
}

export interface PayTo {
  character: string
  realm: string
  region: string
  faction: string
}

/** Where the gold of an order that its advertiser collects is. The rules are in backend/app/services/collected_orders.py. */
export type HandOverState = 'to_collect' | 'to_hand_over' | 'handed_over' | 'arrived' | 'closed' | 'moved'

/** For its advertiser and the admins, in a list. */
export interface HandOverSummary {
  state: HandOverState
  is_cancelled: boolean
  /** The part of their commission that they have already. */
  kept: number
  /** What has still to reach an admin. */
  left: number
  before?: string | null
  /** That time is over, and its advertiser had not said by then that they handed it over. */
  is_late: boolean
}

/** The same in the order itself. The page of an order leaves out what is null. */
export interface HandOver extends HandOverSummary {
  customer: string
  price: number
  /** Their commission: nothing if the order was cancelled. */
  keep: number
  /** What they may take from this gold. In a cancelled order they owe it. */
  commission: number
  rate_display: string
  arrived: number
  code?: string | null
  collect_with?: PayTo | null
  /** Null: an admin says it. */
  to?: PayTo | null
  since?: string | null
  only_customer_says: boolean
  can_say_paid: boolean
  /** In all, with the rest of their orders. */
  owes: number
  pay_back_to?: PayTo | null
}

/** For its customer and the admins: the advertiser who has the gold, or had to. */
export interface CollectedBy {
  name: string
  /** What they still have of the gold of the customer. */
  has: number
  before?: string | null
  /** An admin collects it since then. */
  until?: string | null
  can_say_paid: boolean
}

export interface Order {
  my_payout?: number | null
  /** What the booster who reads it plays in it. Null: from before the roll asked for it. */
  my_role?: GameRole | null
  id: string
  order_number: string
  verification_code: string
  /** Null for a booster who has not taken the order, as the name and the picture. */
  customer_id: string | null
  booster_id: string | null
  advertiser_id: string | null
  service_id: string | null
  bundle_id?: string | null
  /** Its bundle can be bought again now, in the region of the order: in the lists, and for its customer on its page. */
  bundle_on_sale?: boolean
  /** Only the list of the orders of a customer says it. */
  screenshot_count?: number
  /** The dispute that is open about it. For its customer, in their list and on its page: they add to it, and do not open another. For the admins,
   *  only on its page. */
  open_dispute_id?: string | null
  /** Its customer hears of nothing any more. Only for the admins, on its page. */
  customer_is_deleted?: boolean
  status: 'pending' | 'confirmed' | 'rolling' | 'in_progress' | 'completed' | 'cancelled'
  total_gold: number
  needs_price: boolean
  paid_with_balance: boolean
  /** A booster only gets it while the order has to be paid. */
  gold_paid: number
  refund?: Refund | null
  /** Gold that its customer has again. Only their list and the page of the order have it. */
  given_back?: number | null
  /** What a dispute gave back in gold and nobody has written down as given. Only the page of an order has it, for the admins. */
  gold_to_give?: number
  /** Only for an admin: why another one writes down its gold and its price. Null: they can. */
  another_writes?: string | null
  selected_options: Record<string, unknown> | null
  character_name: string
  character_realm: string
  character_class: string | null
  faction: 'alliance' | 'horde'
  region: 'eu' | 'us' | 'kr' | 'tw'
  notes: string | null
  discord_channel_id: string | null
  created_at: string
  scheduled_for?: string | null
  updated_at: string
  completed_at: string | null
  payment_submitted_at: string | null
  // The money of the customer. Only for them and for the admins: whoever does the order, or booked it, does not get it.
  payment_rejection_reason?: string | null
  /** The character that receives its gold. Null: an admin says it in the ticket. */
  pay_to?: PayTo | null
  collected_by?: CollectedBy | null
  /** Only for its advertiser and the admins. The lists have the summary. */
  hand_over?: HandOver | HandOverSummary | null
  /** When an unpaid order is cancelled. Only the checkout and the lookup send it. */
  payment_due_at?: string | null
  // Roll system fields
  roll_ends_at: string | null
  roll_count: number
  service_name?: string
  // Customer Discord info
  customer_discord_username?: string | null
  customer_discord_avatar?: string | null
  // Booster Discord info
  booster_discord_username?: string | null
  booster_discord_avatar?: string | null
  // Multi-booster assembly fields
  assembly_status: 'assembling' | 'ready' | 'in_progress' | 'completed' | null
  assembly_timeout_at: string | null
  required_boosters: number
  role_template_override: Record<string, number> | null
  current_step: 'waiting' | 'preparing' | 'in_progress' | 'final_stage' | 'wrapping_up' | 'waiting_completion' | 'completed' | null
  roll_winner_id?: string | null
  filled_slots?: number | null
  /** The names of who does it, the leader first. Only its page has them. */
  booster_names?: string[]
  order_boosters?: OrderBooster[]
  /** It is kept for this booster, who has not accepted it. Only the lists of a booster say it. */
  waits_for_answer?: boolean
  /** The kind of service and how long it lasts. The lists of a booster have both in the order, and its own page in its service. */
  service_category?: string | null
  estimated_minutes?: number | null
  service?: { category: string; estimated_minutes: number | null } | null
  // Optimistic concurrency control
  version: number
  // One-click reorder tracking
  reorder_from_id: string | null
  // What came off it
  affiliate_balance_used?: number
  loyalty_balance_used?: number
  loyalty_discount_gold?: number | null
  /** Of the price that it was taken off: an admin can write another one later. */
  loyalty_discount_percentage?: number | null
  /** What its line is called, with the name that the tier has now. */
  loyalty_discount_display?: string | null
  /** What it bought in the run of a raid. Null: it is any other order. */
  seat?: SeatOfOrder | null
}

/** What the API says of an order besides, until a booster has it: the roles of its team, the ones that nobody has and the places that somebody has. */
export interface TeamNeeded {
  required_roles: Record<string, number> | null
  free_roles: Record<string, number> | null
  places_taken: number
}

/** An order that is open for a roll, with what the one of the queue says: who is about to roll reads the same. */
export interface RollingOrder extends Order, TeamNeeded {
  /** Why whoever asks leaves it to somebody else, because of what they said of its gold. Null: they can roll. */
  cannot_roll?: string | null
}

export type TransitionType = 'status' | 'step'
export type ActorType = 'customer' | 'booster' | 'advertiser' | 'partner' | 'admin' | 'system'

export interface OrderTransitionHistory {
  id: string
  order_id: string
  transition_type: TransitionType
  from_value: string | null
  to_value: string
  actor_type: ActorType
  /** Whoever is not an admin only reads why the order was cancelled. */
  reason: string | null
  created_at: string
  // Only for the admins
  actor_id?: string | null
  actor_display_name?: string | null
  is_override?: boolean
}

export interface QueueOrder extends TeamNeeded {
  id: string
  order_number: string
  status: string
  total_gold: number
  needs_price: boolean
  paid_with_balance: boolean
  payout_gold: number
  character_name: string
  character_realm: string
  character_class: string | null
  faction: 'alliance' | 'horde'
  region: 'eu' | 'us' | 'kr' | 'tw'
  notes: string | null
  created_at: string
  scheduled_for: string | null
  required_boosters: number
  assembly_status: string | null
  service_name: string | null
  service_category: string | null
  estimated_minutes: number | null
  selected_options: Record<string, unknown> | null
  roll_ends_at: string | null
}

export interface OrderRoll {
  id: string
  booster_id: string
  booster_username: string | null
  role: GameRole | null  // none in the rolls made before it was asked for
  roll_value: number
  rolled_at: string
}

export interface RollResult {
  order_id: string
  order_number: string
  roll_value: number
  current_rolls: OrderRoll[]
  roll_ends_at: string | null
}

export interface AssignedOrder extends TeamNeeded {
  my_role: GameRole | null
  invitation_id?: string
  invitation_role?: string
  invited_by?: string | null
  id: string
  order_number: string
  status: string
  total_gold: number
  needs_price: boolean
  paid_with_balance: boolean
  character_name: string
  character_realm: string
  character_class: string | null
  faction: 'alliance' | 'horde'
  region: 'eu' | 'us' | 'kr' | 'tw'
  notes: string | null
  created_at: string
  scheduled_for: string | null
  required_boosters: number
  selected_options: Record<string, unknown> | null
  service_name: string | null
  service_category: string | null
  estimated_minutes: number | null
  payout_amount: number
  invitation_expires_at: string | null
}

/** What a booster finished: an order, or a raid run with all of its seats. */
export interface CompletedJob {
  order_id: string
  order_number: string
  /** It is a raid run: a booster opens the run, and not the orders of its customers. */
  run_number: number | null
  service_name: string
  character_name: string | null
  character_realm: string | null
  completed_at: string | null
  gold_amount: number
  /** If it was paid. The names are the ones of `earning` in utils/status.ts. */
  status: 'pending' | 'confirmed'
  rating: number | null
}

export interface CompletedJobs {
  jobs: CompletedJob[]
  total: number
  page: number
  page_size: number
}

export interface BoosterEarnings {
  pending_earnings: number
  /** How much of what is pending is in a payout that they have not confirmed. */
  on_its_way: number
  confirmed_earnings: number
  lifetime_earnings: number
}

export interface BoosterPerformance {
  total_completions: number
  average_rating: number | null
  review_count: number
  avg_response_time_minutes: number | null
  acceptance_rate: number | null
}

export interface PerformanceTrendPoint {
  period: string
  completions: number
  avg_rating: number | null
  avg_response_time_minutes: number | null
  earnings: number
}

export interface PeriodComparison {
  completions_delta: number | null
  rating_delta: number | null
  response_time_delta: number | null
  earnings_delta: number | null
}

export interface PerformanceTrendsResponse {
  data: PerformanceTrendPoint[]
  comparison: PeriodComparison
  start_date: string
  end_date: string
  granularity: string
}

/** 1 of 4: the best of the four who have the figure. */
export interface BoosterPlace { place: number; of: number }

/** Null: they do not have the figure. */
export interface BoosterPlaces {
  completions: BoosterPlace | null
  rating: BoosterPlace | null
  response_time: BoosterPlace | null
  acceptance_rate: BoosterPlace | null
}

/** One of the queue that suits this booster: how much, in percent, and why. */
export interface RecommendedOrder extends QueueOrder {
  match_score: number
  reasons: string[]
}

export interface CreateOrderData {
  service_id?: string | null  // null for custom orders, omitted for bundle orders
  bundle_id?: string   // For bundle orders
  character_name: string
  character_realm: string
  character_class?: string
  faction: 'alliance' | 'horde'
  region: 'eu' | 'us' | 'kr' | 'tw'
  selected_options?: Record<string, unknown>
  notes?: string
  referral_code?: string
  use_affiliate_balance?: boolean  // Apply affiliate balance as discount
  affiliate_balance_amount?: number  // The most to use: all of it without this
  use_loyalty_balance?: boolean  // Apply milestone loyalty balance as discount
  loyalty_balance_amount?: number
  expected_to_pay?: number  // What the customer saw that is left to pay: the API refuses an order that asks for more
  reorder_from_id?: string  // Original order ID for one-click reorder tracking
  favorite_id?: string  // The favorite that filled in the window: its uses are counted
  expected_price?: number  // The price the customer saw: the API refuses the order if it is no longer that
  order_id?: string  // What the page calls it: asked twice with the same one, it is one order (useOrderId)
}

export interface UpdateOrderData {
  status?: string
  /** Of the change of status. Everybody in the order reads why it was cancelled. */
  reason?: string
  booster_id?: string
  notes?: string
  discord_channel_id?: string
}

export const ordersApi = {
  /** `sla`: only for the admins, the orders that are late or about to be. */
  list: (params?: { status?: string; sla?: string; my_orders?: boolean; booster_orders?: boolean; game_id?: string; date_from?: string; date_to?: string } & AskedOfTheApi) =>
    api.get('/orders/', { params }),
  get: (id: string) => api.get(`/orders/${id}`),
  lookup: (orderNumber: string) => api.get(`/orders/lookup/${orderNumber}`),
  create: (data: CreateOrderData) => api.post('/orders/', data),
  update: (id: string, data: UpdateOrderData) => api.patch(`/orders/${id}`, data),
  complete: (id: string) => api.post(`/orders/${id}/complete`),
  // Queue
  getQueue: () => api.get<QueueOrder[]>('/orders/queue'),
  getRecommended: (limit?: number) =>
    api.get<RecommendedOrder[]>('/orders/recommended', { params: limit ? { limit } : undefined }),
  // Roll system
  getActiveRolls: () => api.get<RollingOrder[]>('/orders/rolling/active'),
  roll: (id: string, role: GameRole) => api.post<RollResult>(`/orders/${id}/roll`, { role }),
  getRolls: (id: string) => api.get<OrderRoll[]>(`/orders/${id}/rolls`),
  endRoll: (id: string) => api.post(`/orders/${id}/end-roll`),
  // Payment submission
  /** `paidAdvertiser`: the gold went to the advertiser of the order, and not to an admin. The advertiser says it too. */
  submitPayment: (id: string, paidAdvertiser = false) =>
    api.post<Order>(`/orders/${id}/submit-payment`, paidAdvertiser ? { paid_advertiser: true } : undefined),
  handedOver: (id: string) => api.post<Order>(`/orders/${id}/handed-over`),
  // Multi-booster assembly
  teamAction: (id: string, action: string, data?: { booster_id: string; role: string | null }) =>
    api.post(`/orders/${id}/team/${action}`, data),
  // Cancel order
  cancel: (id: string) => api.post(`/orders/${id}/cancel`),
  sendRefund: (id: string, amount: number, reissue: boolean) =>
    api.post<{ refund: Refund; code: string }>(`/orders/${id}/refund/send`, { amount, reissue }),
  confirmRefund: (id: string, code: string) =>
    api.post<Refund>(`/orders/${id}/refund/confirm`, { code }),
  // Transition history
  getHistory: (id: string) => api.get(`/orders/${id}/history`),
  // Assignment accept/decline
  getAssigned: () => api.get<AssignedOrder[]>('/orders/assigned'),
  acceptAssignment: (id: string) => api.post(`/orders/${id}/accept-assignment`),
  declineAssignment: (id: string) => api.post(`/orders/${id}/decline-assignment`),
  // The orders that a booster completed, and what they earned
  getMyCompleted: (params: { page: number; page_size: number }) => api.get<CompletedJobs>('/orders/my-completed', { params }),
  getMyEarnings: () => api.get<BoosterEarnings>('/orders/my-earnings'),
  // Performance metrics
  getMyPerformance: () => api.get<BoosterPerformance>('/orders/my-performance'),
  getMyPerformanceTrends: (params?: { start_date?: string; end_date?: string; granularity?: 'week' | 'month'; time_zone?: string }) =>
    api.get<PerformanceTrendsResponse>('/orders/my-performance/trends', { params }),
  getMyPlaces: () => api.get<BoosterPlaces>('/orders/my-performance/places'),
}
