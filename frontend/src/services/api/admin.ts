import { api, type AskedOfTheApi } from './client'
import type { User } from './auth'
import { everyPage } from '../../utils/everyPage'
import type { Team } from '../../utils/team'
import type { HandOver, Order, Refund } from './orders'

/** What came with the gold of a customer: the code of their order, or none. */
export interface CameWith {
  payment_code?: string
  without_code?: boolean
  /** It came for a seat of a run that somebody else has: the order is cancelled, and this gold goes back to its customer. */
  give_back?: boolean
}

export interface CreateTransactionData extends CameWith {
  order_id: string
  type: 'payment' | 'refund' | 'payout'
  gold_amount: number
  character_received: string
  realm_received: string
  notes?: string
  total_gold?: number  // Override order total (for price negotiations)
  payment_method?: 'trade' | 'mail'
  /** Of an order that its advertiser collects, or did: who gave the gold. */
  given_by?: 'customer' | 'advertiser'
  /** How much of the order was written down when the admin looked at it: the API writes nothing if it is another one now. */
  arrived_before: number
}

/** The payment that a customer says they sent, with what was left to pay when the admin looked at it. */
export interface PaymentConfirmed extends CameWith {
  left: number
}

export interface OrderPayment extends Omit<CreateTransactionData, 'type'> {
  /** Only if it changes. */
  team?: Team
}

export interface AdminReview {
  id: string
  order_id: string
  order_number: string | null
  customer_id: string
  customer_name: string
  customer_avatar: string | null
  booster_id: string | null
  booster_name: string | null
  booster_avatar: string | null
  /** With more than one, the booster is the one who led them. */
  team_size: number
  service_name: string
  rating: number
  communication_rating: number | null
  speed_rating: number | null
  skill_rating: number | null
  would_recommend: boolean | null
  comment: string | null
  is_public: boolean
  /** Who took it out of the website, and since when. Null: nobody did. */
  hidden: { by: string; at: string } | null
  /** They did its order, or led it, so another admin hides it or shows it again. */
  is_about_them?: boolean
  created_at: string
  updated_at: string | null
}

/** Of all of them but the hidden ones. Null: nobody has said it yet. */
export interface AdminReviewStats {
  /** With the hidden ones. */
  total_reviews: number
  average_rating: number | null
  average_communication: number | null
  average_speed: number | null
  average_skill: number | null
  recommend_rate: number | null
  rating_distribution: Record<number, number>
}

export interface AdminCreateOrderData {
  service_id: string
  customer_discord_id: string
  total_gold: number
  character_name: string
  character_realm: string
  character_class?: string | null
  faction: 'alliance' | 'horde'
  region: 'eu' | 'us' | 'kr' | 'tw'
  notes?: string | null
  required_boosters?: number
  role_template_override?: Record<string, number> | null
  order_id?: string  // see useOrderId
}

export interface AdminOrderResponse {
  id: string
  order_number: string
  verification_code: string
  status: string
  total_gold: number
  required_boosters: number
  assembly_status: string | null
  role_template_override: Record<string, number> | null
  payout_per_booster: number
}

type TierLevel = 'bronze' | 'silver' | 'gold' | 'platinum' | 'diamond'

/** What an advertiser earns in a tier. Rates are in basis points: 100 of them are 1%. */
export interface AdvertiserTier {
  id: string
  tier_level: TierLevel
  display_name: string
  /** Null: no orders lead to it, and only an admin gives it. */
  min_orders_30d: number | null
  min_completion_rate: number
  how_to_reach: string
  commission_rate_bp: number
  booster_rate_bp: number
  platform_rate_bp: number
  color: string
  updated_at: string
}

/** updated_at is the one that was read: the API refuses the change if somebody else came first. */
export type AdvertiserTierUpdate = Pick<AdvertiserTier, 'updated_at' | 'min_orders_30d' | 'min_completion_rate' | 'commission_rate_bp'>

export interface LoyaltyTier {
  id: string
  tier_level: TierLevel
  display_name: string
  min_completed_orders: number
  discount_percentage: number
  color: string
  updated_at: string
}

export type LoyaltyTierUpdate = Pick<LoyaltyTier, 'updated_at' | 'min_completed_orders' | 'discount_percentage'>

export interface MilestoneConfig {
  id: string
  milestone: string
  label: string
  order_threshold: number
  reward_type: string
  reward_value: number
  description: string | null
  icon: string | null
  is_active: boolean
  retroactive: boolean
  /** The most gold that it can give, with the orders that it asks for and what the others give now. */
  most_gold: number
  created_at: string
  updated_at: string
}

export interface MilestoneConfigUpdate {
  updated_at: string
  label?: string
  order_threshold?: number
  reward_type?: string
  reward_value?: number
  description?: string
  icon?: string
  is_active?: boolean
  retroactive?: boolean
}

/** What each of the two gets when somebody uses the code of a friend. Rates are in basis points. */
export interface ReferralReward {
  id: string
  rate_bp: number
  max_gold: number
  is_active: boolean
  booster_rate_bp: number
  /** The highest one. */
  affiliate_rate_bp: number
  updated_at: string
}

export type ReferralRewardUpdate = Pick<ReferralReward, 'updated_at' | 'rate_bp' | 'max_gold' | 'is_active'>

/** A character that receives the gold of the customers of a region and faction. */
export interface GoldReceiver {
  id: string
  region: 'eu' | 'us' | 'kr' | 'tw'
  faction: 'alliance' | 'horde'
  character_name: string
  character_realm: string
  is_active: boolean
  /** The first one that is on: what a new order says. */
  is_shown: boolean
  /** Whose it is. Null: of the platform. They can collect with it the gold of the orders that they book there. */
  advertiser?: { id: string; name: string } | null
}

export interface GoldReceivers {
  receivers: GoldReceiver[]
  /** The places without one, and how many unpaid orders wait for it. */
  missing: (Pick<GoldReceiver, 'region' | 'faction'> & { waiting: number })[]
  /** Who can be let to collect. */
  advertisers?: { id: string; name: string }[]
}

/** An order whose gold is with its advertiser, or has to go back to its customer since they collected it. */
export interface HandOverRow extends Pick<
  Order, 'id' | 'order_number' | 'status' | 'service_id' | 'bundle_id' | 'booster_id' | 'required_boosters' | 'character_name'
    | 'character_realm' | 'region' | 'faction' | 'total_gold' | 'gold_paid' | 'created_at'
> {
  service_name: string
  customer: string
  customer_id: string
  advertiser: { id: string; name: string; is_advertiser: boolean; is_banned: boolean }
  refund: Refund | null
  hand_over: HandOver
  /** Why another admin does it. Null: whoever asks can. */
  another_writes: string | null
}

/** Gold that goes back to a customer. `how`: with the code of a receipt, written down by hand, in Advertiser Payouts because its advertiser
 *  collected the order, not until its raid run is closed, or not until somebody writes down the gold of its order. */
export interface RefundRow extends Pick<
  Order, 'id' | 'order_number' | 'status' | 'character_name' | 'character_realm' | 'region' | 'faction' | 'customer_id' | 'advertiser_id' | 'seat' | 'gold_paid'
> {
  service_name: string
  customer: string
  /** Only if they collected it. */
  advertiser: string | null
  gold: number
  since: string
  how: 'receipt' | 'by_hand' | 'advertiser' | 'after_run' | 'unwritten'
  refund: Refund | null
  gold_to_give: number
  /** What whoever writes down the gold of its order needs, if that goes first. */
  to_write?: Pick<Order, 'total_gold' | 'verification_code'> | null
  /** Why another admin gives it. Null: whoever asks can. */
  another_writes: string | null
}

/** A row of Transactions. The payouts of the advertisers are there too, and one of them can be of several orders. */
export interface Transaction {
  id: string
  order_id: string | null
  order_number: string | null
  service_name: string | null
  type: 'payment' | 'refund' | 'payout' | 'advertiser_payout' | 'commission_kept' | 'paid_back'
  /** In words. */
  type_name: string
  /** Whoever has the gold since then: a character of the platform, or somebody by their name. */
  received_by: string
  /** The character of that somebody, if it was written down. */
  received_with: string | null
  gold_amount: number
  paid_by_character: string | null
  paid_by_realm: string | null
  payment_method: string | null
  confirmed_by_discord_username: string | null
  confirmed_at: string | null
  notes: string | null
  created_at: string
  /** It is of an order that its advertiser collects, and what is written down in it can still be taken off. */
  can_undo?: boolean
  /** The same, and why another admin does it. */
  another_undoes?: string | null
}

export interface TransactionStats {
  total_payments_received: number
  total_refunds: number
  total_payouts: number
  total_advertiser_payouts: number
  net_gold: number
  /** Of the net gold, what is of the customers. */
  pending_refunds: number
  top_receiving_characters: { character: string; realm: string; total_gold: number; transaction_count: number }[]
}

/** What an admin says of gold that they cannot write down (collected_orders.decide). */
export type HandOverDecision = 'paid' | 'not_arrived' | 'not_paid' | 'covered' | 'undo'

/** As the API compares them: neither spaces nor capitals matter. Gold without a code is of whatever order the admin says. */
async function hasRightCode({ order_id, payment_code }: Omit<OrderPayment, 'team'>): Promise<boolean> {
  if (!payment_code) return true
  const { data } = await api.get<{ verification_code: string }>(`/orders/${order_id}`)
  return payment_code.replace(/\s/g, '').toUpperCase() === data.verification_code.toUpperCase()
}

interface Owed {
  /** Who waits for gold that nobody has sent, the one who has waited most first. */
  waiting: { id: string; name: string; gold: number; since: string }[]
  /** The payouts that are open. `to_send`: the ones whose gold nobody has sent. */
  started: { payouts: number; gold: number; to_send: number }
}

export interface AdminStats {
  total_orders: number
  orders_by_status?: Record<string, number>
  total_gold_earned: number
  orders_today: number
  /** Each figure, and the same one of the 7 days before. */
  last_7_days: Record<'orders' | 'earnings', { now: number; before: number }>
}

/** Who can be given an order. The rest of their account is for the admins of the users. */
export type BoosterToChoose = Pick<
  User, 'id' | 'discord_id' | 'discord_username' | 'discord_avatar' | 'roles' | 'is_available' | 'is_banned' | 'said_specialties'
>

/** A line of the Audit Log. What the app did by itself is of "System", and the reason is in its details. */
export interface AuditLogEntry {
  id: string
  user_id: string | null
  user_name: string | null
  user_role: string | null
  action: string
  /** In words: "Refund Issued". */
  action_name: string
  resource_type: string | null
  /** In words too: "Raid run". `resource_name` says which one. */
  resource_type_name: string | null
  resource_id: string | null
  resource_name: string | null
  details: Record<string, unknown>
  ip_address: string | null
  created_at: string
}

export const adminApi = {
  createOrder: (data: AdminCreateOrderData) =>
    api.post<AdminOrderResponse>('/admin/orders', data),
  /** `today`: when the day of whoever looks begins. */
  getStats: (today?: string) => api.get<AdminStats>('/admin/stats', { params: { today } }),
  getOwed: () => api.get<{ boosters: Owed; advertisers: Owed }>('/admin/owed'),
  /** All of them: the page searches here. */
  listUsers: (role?: string) => everyPage(100, (page) => api.get<User[]>('/admin/users', { params: { role, page, page_size: 100 } }).then(({ data }) => ({ rows: data }))),
  updateUser: (id: string, data: { role?: string; roles?: string[]; is_available?: boolean; advertiser_tier?: string; specialties?: string[] }) =>
    // `roles_in_discord`: false if Discord did not take the new roles. Then the website goes back to what the server says.
    // `has_gold`: what somebody who is no advertiser any more still has of their customers, and owes.
    api.patch<{ roles_in_discord: boolean | null; has_gold?: string | null; said_specialties?: string[] | null }>(`/admin/users/${id}`, data),
  // `discord`: whether Discord did it too. Here it is done in any case.
  banUser: (id: string, ban: boolean, reason?: string) =>
    api.post<{ message: string; discord: boolean; has_gold?: string | null }>(`/admin/users/${id}/ban`, null, { params: { ban, reason } }),
  // `open`: why they cannot be deleted yet, and `orders` the id of each order that it names. `has_history`: their orders stay without them.
  // `balance`: what they lose with the account.
  beforeDeleting: (id: string) =>
    api.get<{ open: string[]; orders: Record<string, string>; has_history: boolean; balance: number }>(`/admin/users/${id}/deletion`),
  /** All that they owe as an affiliate. `owes`: as the admin reads it, and another amount is refused. They read the reason. */
  forgiveDebt: (id: string, data: { owes: number; reason: string }) => api.post<{ forgiven: number }>(`/admin/users/${id}/forgive-debt`, data),
  /** Every session of theirs ends. Only the owner. */
  signOut: (id: string) => api.post<{ message: string }>(`/admin/users/${id}/sign-out`),
  deleteUser: (id: string) =>
    api.delete<{ message: string; discord: boolean }>(`/admin/users/${id}`),
  overrideTier: (userId: string, newTier: string, reason?: string) =>
    api.post(`/admin/tiers/override/${userId}`, { new_tier: newTier, reason }),
  updatePermissions: (userId: string, permissions: string[]) =>
    api.patch(`/admin/users/${userId}/permissions`, { permissions }),
  /** All of them, by their name: an order can be given to any. */
  listBoosters: (availableOnly?: boolean) =>
    everyPage(100, (page) => api.get<BoosterToChoose[]>('/admin/boosters', { params: { available_only: availableOnly, page, page_size: 100 } }).then(({ data }) => ({ rows: data }))),
  assignBooster: (orderId: string, boosterId: string, version?: number) =>
    api.post(`/admin/orders/${orderId}/assign`, null, { params: { booster_id: boosterId, version } }),
  recordTransaction: (data: CreateTransactionData) =>
    api.post('/transactions', data),
  setOrderTeam: (orderId: string, { boosters, roles }: Team) =>
    api.put(`/admin/orders/${orderId}/team`, { required_boosters: boosters, role_template_override: roles }),
  /** The team goes first: the payment can confirm the order, and its roll opens at once. Not with the code of another order: the
   *  API refuses that payment, and says why, and the team of this order stays as it was. */
  recordPayment: async ({ team, ...payment }: OrderPayment) => {
    if (team && await hasRightCode(payment)) await adminApi.setOrderTeam(payment.order_id, team)
    return adminApi.recordTransaction({ ...payment, type: 'payment' })
  },
  listTransactions: (params?: { order_id?: string } & AskedOfTheApi) =>
    api.get<{ transactions: Transaction[]; total: number }>('/transactions', { params }),
  getTransactionStats: () =>
    api.get<TransactionStats>('/transactions/stats/summary'),
  getRefunds: () =>
    api.get<{ refunds: RefundRow[] }>('/admin/refunds'),
  /** `only`: without the orders, which are all the ones of the year. */
  getBoosterEarnings: (only?: 'totals') =>
    api.get('/admin/booster-earnings', { params: { only } }),
  getAdvertiserEarnings: (only?: 'totals') =>
    api.get('/admin/advertiser-earnings', { params: { only } }),
  getReviews: (params?: { page?: number; page_size?: number }) =>
    api.get<{ reviews: AdminReview[]; total: number; stats: AdminReviewStats | null }>('/admin/reviews', { params }),
  setReviewHidden: (id: string, is_hidden: boolean) =>
    api.put<Pick<AdminReview, 'id' | 'hidden'>>(`/admin/reviews/${id}/hidden`, { is_hidden }),

  // Payment confirmation/rejection
  confirmPayment: (orderId: string, came?: PaymentConfirmed) =>
    api.post(`/admin/orders/${orderId}/confirm-payment`, came),
  rejectPayment: (orderId: string, reason: string) =>
    api.post(`/admin/orders/${orderId}/reject-payment`, { reason }),
  overrideOrderStatus: (orderId: string, status: string, reason: string, version: number) =>
    api.post(`/admin/orders/${orderId}/override-status`, { status, reason, version }),
  reassignBooster: (orderId: string, newBoosterId: string, reason: string, version: number) =>
    api.post(`/admin/orders/${orderId}/reassign`, { new_booster_id: newBoosterId, reason, version }),
  reviewPartialCompletion: (orderId: string, decision: 'complete' | 'reassign' | 'continue', reason: string, version: number) =>
    api.post(`/admin/orders/${orderId}/review-partial-completion`, { decision, reason, version }),

  // Audit Logs
  getAuditLogs: ({ page = 1, page_size = 50, ...params }: {
    action?: string; user_id?: string; resource_type?: string; resource_id?: string; start_date?: string; end_date?: string
  } & AskedOfTheApi) =>
    api.get<{ logs: AuditLogEntry[]; total: number; orders: Record<string, string> }>('/admin/audit-logs', { params: { ...params, limit: page_size, offset: (page - 1) * page_size } }),
  /** Everybody who is in it, and not only in the page that comes. */
  getAuditUsers: () =>
    api.get<{ users: { id: string; name: string }[] }>('/admin/audit-logs/users'),
  /** What the log has, for its filters: `label` is in words, and in the order of the alphabet. */
  getAuditActions: () =>
    api.get<{ actions: { value: string; label: string }[] }>('/admin/audit-logs/actions'),
  getResourceTypes: () =>
    api.get<{ resource_types: { value: string; label: string }[] }>('/admin/audit-logs/resource-types'),

  // Bulk Import
  bulkImportOrders: (file: File) => {
    const formData = new FormData()
    formData.append('file', file)
    return api.post('/admin/bulk-import/orders', formData)
  },
  getBulkImportTemplate: () =>
    api.get('/admin/bulk-import/template'),

  // Assembly management
  extendAssemblyTimeout: (orderId: string, minutes: number) =>
    api.post(`/admin/orders/${orderId}/assembly/extend-timeout`, { minutes }),
  partialApproveAssembly: (orderId: string) =>
    api.post(`/admin/orders/${orderId}/assembly/partial-approve`),

  // Gold receivers
  getGoldReceivers: () =>
    api.get<GoldReceivers>('/admin/gold-receivers'),
  addGoldReceiver: (data: Pick<GoldReceiver, 'region' | 'faction' | 'character_name' | 'character_realm'> & { advertiser_id?: string }) =>
    api.post<GoldReceiver>('/admin/gold-receivers', data),
  turnGoldReceiver: (id: string, isActive: boolean) =>
    api.patch<GoldReceiver>(`/admin/gold-receivers/${id}`, { is_active: isActive }),
  removeGoldReceiver: (id: string) =>
    api.delete(`/admin/gold-receivers/${id}`),

  // The gold that the advertisers collect
  getHandOvers: () =>
    api.get<{ orders: HandOverRow[] }>('/admin/hand-overs'),
  decideHandOver: (orderNumber: string, what: HandOverDecision, reason: string) =>
    api.post<HandOverRow>(`/admin/hand-overs/${encodeURIComponent(orderNumber)}`, { what, reason }),

  // Rates & Rewards
  getAdvertiserTiers: () =>
    api.get<AdvertiserTier[]>('/admin/tiers'),
  updateAdvertiserTier: (tier: TierLevel, data: AdvertiserTierUpdate) =>
    api.put<AdvertiserTier>(`/admin/tiers/${tier}`, data),
  getLoyaltyTiers: () =>
    api.get<LoyaltyTier[]>('/admin/loyalty-tiers'),
  updateLoyaltyTier: (tier: TierLevel, data: LoyaltyTierUpdate) =>
    api.put<LoyaltyTier>(`/admin/loyalty-tiers/${tier}`, data),
  getMilestoneConfigs: () =>
    api.get<MilestoneConfig[]>('/admin/milestone-configs'),
  updateMilestoneConfig: (milestone: string, data: MilestoneConfigUpdate) =>
    api.put<MilestoneConfig>(`/admin/milestone-configs/${milestone}`, data),
  getReferralReward: () =>
    api.get<ReferralReward>('/admin/referral-reward'),
  updateReferralReward: (data: ReferralRewardUpdate) =>
    api.put<ReferralReward>('/admin/referral-reward', data),

  // Walkthrough
  markWalkthroughSeen: () =>
    api.patch('/admin/me/walkthrough'),
}
