/** An API with more rows than a page: it searches, puts in order and cuts them, as the real one (backend/app/list_pages.py). */

export const ADMIN = {
  id: 'admin-1', discord_id: '1', discord_username: 'Boss', discord_avatar: null, role: 'admin', roles: ['customer', 'admin'], is_guild_member: true, is_owner: false,
  admin_permissions: [
    'MANAGE_ORDERS', 'MANAGE_PAYMENTS', 'MANAGE_USERS', 'MANAGE_RECRUITMENT', 'MANAGE_TIERS', 'VIEW_AUDIT_LOGS', 'MANAGE_CATALOG', 'MANAGE_SYSTEM',
  ], has_seen_walkthrough: true,
};
export const LONG = 'Ángela-Sofía de los Ríos y Peñaranda III';
const NAMES = ['Zoë', 'Leo', LONG, 'Ana', 'Bruno'];
const two = (n: number) => String(n).padStart(2, '0');
/** `n` minutes after ten, on the day of the tests. */
const at = (n: number) => `2026-12-${two(1 + Math.floor(n / 600))}T${two(10 + Math.floor((n % 600) / 60))}:${two(n % 60)}:00`;
const uuid = (n: number) => `00000000-0000-4000-8000-${String(n).padStart(12, '0')}`;

export const order = (n: number, more: object = {}) => ({
  id: uuid(n), order_number: `WOW-${String(n).padStart(4, '0')}`, verification_code: 'PAY-ABC123XY', customer_id: 'user-1', customer_discord_username: NAMES[n % 5],
  customer_discord_avatar: null, booster_id: null as string | null, booster_discord_username: null as string | null, advertiser_id: null, service_id: 'service-1',
  service_name: n % 7 ? 'Mythic+ 10' : 'Zeppelin tour', status: 'completed', total_gold: 50000, gold_paid: 50000, needs_price: false, paid_with_balance: false,
  selected_options: null, character_name: 'Árthás', character_realm: 'Argent Dawn', character_class: null, faction: 'alliance', region: 'eu', notes: null,
  discord_channel_id: null, created_at: at(n), updated_at: at(n), completed_at: null, payment_submitted_at: null as string | null, payment_rejection_reason: null, roll_ends_at: null,
  roll_count: 0, roll_winner_id: null, assembly_status: null, assembly_timeout_at: null, required_boosters: 1, role_template_override: null, current_step: null, version: 1,
  reorder_from_id: null, order_boosters: [] as object[], pay_to: null, ...more,
});
type Row = { id: string; [field: string]: any };

export const pages = <T extends Row>(rows: () => T[], looks: string[], name: string, filters: Record<string, (row: T, value: string) => boolean> = {}) => {
  const asked: Record<string, string>[] = [];
  const answer = (_body: any, query: URLSearchParams) => {
    asked.push(Object.fromEntries(query));
    const size = Number(query.get('page_size') ?? query.get('limit') ?? 20), page = Number(query.get('page') ?? 1);
    const from = query.has('offset') ? Number(query.get('offset')) : (page - 1) * size, text = (query.get('search') ?? '').trim().toLowerCase();
    let found = rows().filter((row) => Object.entries(filters).every(([filter, keeps]) => !query.get(filter) || keeps(row, query.get(filter)!)));
    if (text) found = found.filter((row) => looks.some((field) => String(row[field] ?? '').toLowerCase().includes(text)));
    const sort = query.get('sort') ?? 'created_at', way = query.has('sort') && query.get('direction') !== 'desc' ? 1 : -1;
    found = [...found].sort((a, b) => way * (a[sort] < b[sort] ? -1 : a[sort] > b[sort] ? 1 : a.id < b.id ? -1 : 1));
    return { json: { [name]: found.slice(from, from + size), total: found.length, page, page_size: size } };
  };
  return { answer, asked };
};

const nobody = { payouts: 0, gold: 0, to_send: 0 };
const NO_ONE_WAITS = { boosters: { waiting: [], started: nobody }, advertisers: { waiting: [], started: nobody } };
export const STATS = {
  total_orders: 130, orders_by_status: { completed: 90, pending: 31, confirmed: 6, cancelled: 3 }, total_gold_earned: 78750, orders_today: 4,
  last_7_days: { orders: { now: 12, before: 8 }, earnings: { now: 9000, before: 12000 } },
};
const NO_STATS = {
  total_orders: 0, orders_by_status: {}, total_gold_earned: 0, orders_today: 0, last_7_days: { orders: { now: 0, before: 0 }, earnings: { now: 0, before: 0 } },
};
export const person = (n: number, name: string, status = 'pending') => ({
  id: `app-${name}-${n}`, discord_id: `90000000000000${100 + n}`, discord_username: `${name} ${n}`, character_name: 'Thrall', character_realm: 'Draenor', region: 'EU', status,
  admin_notes: null, reviewed_by: null, reviewed_at: null, created_at: at(n), updated_at: at(n), experience_description: 'Years of it', specialties: ['raid'], hours_per_week: 10,
  raiderio_url: null, warcraftlogs_url: null, previous_communities: null, languages: ['English'], why_join: 'To sell', other: null as { id: string; status: string } | null,
});
const paged = (rows: object[]) => (_body: any, query: URLSearchParams) => {
  const size = Number(query.get('page_size') ?? 50), wanted = rows.filter((row: any) => !query.get('status') || row.status === query.get('status'));
  return { json: wanted.slice((Number(query.get('page') ?? 1) - 1) * size, Number(query.get('page') ?? 1) * size) };
};
const review = (n: number, more: object = {}) => ({
  id: `review-${n}`, order_id: uuid(n), order_number: `WOW-${String(n).padStart(4, '0')}`, customer_id: 'user-1', customer_name: NAMES[n % 5], customer_avatar: null, booster_id: 'booster-1',
  booster_name: 'Bea', booster_avatar: null, team_size: 1, service_name: 'Mythic+ 10', rating: 5, communication_rating: null, speed_rating: null, skill_rating: null,
  would_recommend: true, comment: `Opinion number ${n}`, is_public: true, created_at: at(n), updated_at: null, ...more,
});
const REVIEW_STATS = {
  total_reviews: 60, average_rating: 4.25, average_communication: null, average_speed: 3.5, average_skill: 4, recommend_rate: 66.7,
  rating_distribution: { 1: 5, 2: 0, 3: 5, 4: 10, 5: 40 },
};
const waits = (id: string, name: string, gold: number) => ({ id, name, gold, since: at(1) });
const place = (id: string, name: string, gold: number) => ({
  booster_id: id, booster_name: name, booster_discord_id: '5', total_unpaid_gold: gold, order_count: 1, problem: null,
  unpaid_orders: [{ order_ids: [uuid(1)], order_number: 'WOW-0001', run_number: null, payout_amount: gold, completed_at: at(1) }],
});
export const payout = (n: number, more: object = {}) => ({
  id: `payout-${n}`, booster_id: 'b-2', booster_name: 'Bea', advertiser_id: 'a-1', advertiser_name: 'Bruno', admin_id: ADMIN.id, admin_name: 'Boss', amount: 20000, status: 'confirmed',
  created_at: at(n), sent_at: at(n), confirmed_at: at(n), expires_at: '2126-12-31T10:00:00', notes: null, order_numbers: ['WOW-0002'],
  orders: [{ order_number: 'WOW-0002', order_id: uuid(2), run_number: null }], wrong_amount: null, kind: 'payout', kept_order_number: null, kept_order_id: null, ...more,
});
export const seller = (id: string, name: string, unpaid: number, waiting: number, more: object = {}) => ({
  id, discord_username: name, discord_avatar: null, advertiser_tier: 'silver', is_advertiser: true, is_banned: false, total_earnings: 50000, total_paid: 50000 - unpaid, had: 0, unpaid, owes: 0,
  completed_orders: 3, in_progress_orders: 0, unpaid_order_ids: unpaid ? [uuid(3), uuid(4)] : [], waiting, waiting_order_ids: waiting ? [uuid(4)] : [], ...more,
});
export const dispute = (n: number, status: string) => ({
  id: `dispute-${n}`, order_id: uuid(n), order_number: `WOW-${String(n).padStart(4, '0')}`, customer_id: 'user-1', customer_name: 'Zoë', booster_id: null, booster_name: null, team: null,
  category: 'timing', subject: `${status} ${n}`, status, assigned_to: null, assigned_name: null, resolution_type: null, created_at: at(n), resolved_at: null,
  evidence_count: 0, message_count: 0,
});

/** 130 orders, 31 of them without payment and 4 late, 230 transactions, 260 lines of the audit log and 60 reviews. */
export function manyOfEach() {
  const orders = Array.from({ length: 130 }, (_, i) => order(i + 1, i < 31 ? { status: 'pending', gold_paid: 0 } : i < 37 ? { status: 'confirmed' } : i < 40 ? { status: 'cancelled' } : {}));
  const late = new Map(orders.slice(31, 35).map(({ id }, i) => [id, ['warning', 'critical', 'breached', 'breached'][i]]));
  const transactions = Array.from({ length: 230 }, (_, i) => ({
    id: `transaction-${i + 1}`, order_id: uuid(1 + (i % 130)), type: i % 9 ? 'payment' : 'refund', type_name: i % 9 ? 'Payment' : 'Refund', received_by: i % 9 ? 'Bankalt-Draenor' : 'Zoë', received_with: i % 9 ? null : 'Bankalt-Draenor', gold_amount: 1000 + i, paid_by_discord_id: null, paid_by_character: null, paid_by_realm: null,
    character_received: 'Bankalt', realm_received: 'Draenor', payment_method: 'trade', confirmed_by_discord_id: '1', confirmed_by_discord_username: i ? 'Boss' : 'Quinn',
    confirmed_at: at(i), notes: null, created_at: at(i), order_number: `WOW-${String(1 + (i % 130)).padStart(4, '0')}`, service_name: 'Mythic+ 10',
  }));
  const logs = Array.from({ length: 260 }, (_, i) => ({
    id: `log-${String(i).padStart(3, '0')}`, user_id: i ? ADMIN.id : 'admin-2', user_name: i ? 'Boss' : LONG, user_role: 'admin', action: i ? 'order_completed' : 'order_cancelled',
    action_name: i ? 'Order Completed' : 'Order Cancelled', resource_type: 'order', resource_type_name: 'Order', resource_id: uuid(1), resource_name: `WOW-${String(1 + (i % 130)).padStart(4, '0')}`, details: {}, ip_address: null, created_at: at(i),
  }));
  const reviews = Array.from({ length: 60 }, (_, i) => review(i + 1));
  const disputes = ['open', 'under_review', 'escalated', 'resolved', 'closed'].map((status, i) => dispute(i + 1, status));
  const lists = {
    orders: pages(() => orders, ['order_number', 'customer_discord_username', 'service_name'], 'orders', {
      status: (row, value) => row.status === value, sla: (row) => late.has(row.id),
    }),
    transactions: pages(() => transactions, ['order_number', 'type_name', 'received_by', 'confirmed_by_discord_username'], 'transactions'),
    logs: pages(() => logs, ['user_name', 'action', 'resource_name', 'resource_type'], 'logs', {
      action: (row, value) => row.action === value, user_id: (row, value) => row.user_id === value,
    }),
    reviews: pages(() => reviews, [], 'reviews'),
    late: pages(() => orders.filter(({ id }) => late.has(id)).map((one) => ({
      ...one, order_id: one.id, sla_status: late.get(one.id), booster_name: null, config: null,
      breaches: [{ type: 'assignment', status: late.get(one.id), expected_by: at(0), ...(late.get(one.id) === 'breached' ? { minutes_over: 90, percentage: 250 } : { percentage: 93 }) }],
    })), [], 'orders'),
  };
  const started = payout(2, { status: 'pending', sent_at: null, confirmed_at: null });
  const answers = {
    'GET /orders/': lists.orders.answer, '/transactions': lists.transactions.answer, '/admin/audit-logs': lists.logs.answer, '/admin/audit-logs/actions': { actions: [] },
    '/admin/audit-logs/resource-types': { resource_types: [{ value: 'order', label: 'Order' }] }, '/admin/audit-logs/users': { users: [{ id: 'admin-2', name: LONG }, { id: ADMIN.id, name: 'Boss' }] },
    '/admin/reviews': (body: any, query: URLSearchParams) => ({ json: { ...lists.reviews.answer(body, query).json, stats: REVIEW_STATS } }),
    '/transactions/stats/summary': {
      total_payments_received: 1_000_000, total_refunds: 0, pending_refunds: 0, total_payouts: 0, total_advertiser_payouts: 0, net_gold: 0, top_receiving_characters: [],
    },
    '/operations/sla/active': (body: any, query: URLSearchParams) => ({
      json: { ...lists.late.answer(body, query).json, by_status: { warning: 1, critical: 1, breached: 2 }, limit: 50, offset: 0 },
    }),
    '/admin/stats': STATS, '/analytics/revenue': { total_orders: 3, total_revenue: 1000 }, '/admin/boosters': [], '/admin/gold-receivers': { receivers: [], missing: [] },
    '/admin/owed': {
      boosters: { waiting: [waits('b-1', 'Ana', 15000), waits('b-2', 'Bea', 20000), waits('b-3', LONG, 1_250_000), waits('b-4', 'Cid', 5000)], started: { payouts: 2, gold: 60000, to_send: 1 } },
      advertisers: { waiting: [waits('a-1', 'Bruno', 20000), waits('a-2', LONG, 2000)], started: { payouts: 1, gold: 20000, to_send: 0 } },
    },
    '/booster-payments/queue': {
      queue: [place('b-1', 'Ana', 15000), place('b-3', LONG, 1_250_000), place('b-4', 'Cid', 5000)],
      active_payments: [started, payout(3, { booster_id: 'b-5', booster_name: 'Dora', amount: 40000, status: 'awaiting_confirmation', confirmed_at: null })],
    },
    '/booster-payments': { payments: Array.from({ length: 50 }, (_, i) => payout(i + 1)), total: 132 }, '/admin/booster-earnings': { orders: [], booster_totals: [] },
    '/admin/advertiser-earnings': { orders: [], advertisers: [seller('a-1', 'Bruno', 20000, 20000), seller('a-2', LONG, 22000, 2000), seller('a-3', 'Eva', 20000, 0)] },
    '/advertiser-payments': { payments: Array.from({ length: 50 }, (_, i) => payout(i + 1)), total: 77 }, '/admin/hand-overs': { orders: [] }, '/admin/refunds': { refunds: [] },
    '/advertiser-payments/open': { payments: [payout(1, { status: 'awaiting_confirmation', confirmed_at: null })], total: 1 },
    '/operations/disputes/stats': { total: 5, open: 3, resolved: 1, resolution_rate: 20, by_category: {} },
    '/operations/disputes': (_body: any, query: URLSearchParams) => {
      const status = query.get('status'), some = disputes.filter((one) => !status || (status === 'unresolved' ? !['resolved', 'closed'].includes(one.status) : one.status === status));
      return { json: { disputes: some, total: some.length } };
    },
    '/admin/booster-applications/stats': { pending: 3 }, '/admin/advertiser-applications/stats': { pending: 1 },
    '/admin/booster-applications': paged(Array.from({ length: 112 }, (_, i) => person(i, 'Booster', i < 3 ? 'pending' : 'approved'))),
    '/admin/advertiser-applications': paged([person(1, 'Advertiser')]),
    ...Object.fromEntries(orders.slice(0, 3).flatMap((one) => [[`/orders/${one.id}`, one], [`/orders/${one.id}/history`, []], [`/orders/${one.id}/screenshots`, []]])),
  };
  return { answers, lists, orders };
}

/** The same panel on its first day. */
export const nothingYet = () => ({
  ...manyOfEach().answers, 'GET /orders/': { orders: [], total: 0, page: 1, page_size: 25 }, '/transactions': { transactions: [], total: 0 }, '/admin/audit-logs': { logs: [], total: 0 },
  '/admin/audit-logs/users': { users: [] }, '/operations/sla/active': { total: 0, by_status: {}, limit: 50, offset: 0, orders: [] }, '/admin/stats': NO_STATS, '/admin/owed': NO_ONE_WAITS,
  '/admin/reviews': { reviews: [], total: 0, stats: {
    total_reviews: 0, average_rating: null, average_communication: null, average_speed: null, average_skill: null, recommend_rate: null, rating_distribution: { 1: 0, 2: 0, 3: 0, 4: 0, 5: 0 },
  } },
  '/booster-payments/queue': { queue: [], active_payments: [] }, '/booster-payments': { payments: [], total: 0 }, '/admin/advertiser-earnings': { orders: [], advertisers: [] },
  '/advertiser-payments': { payments: [], total: 0 }, '/advertiser-payments/open': { payments: [], total: 0 }, '/operations/disputes': { disputes: [], total: 0 }, '/operations/disputes/stats': { total: 0, open: 0, resolved: 0, resolution_rate: null, by_category: {} },
  '/admin/booster-applications/stats': { pending: 0 }, '/admin/advertiser-applications/stats': { pending: 0 }, '/admin/booster-applications': [], '/admin/advertiser-applications': [],
});
