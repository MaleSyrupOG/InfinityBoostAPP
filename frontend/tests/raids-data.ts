/** The answers of the API about the raids (backend/app/routers/raids.py, services.py and config.py), for the tests that show them. */

export const CLASSES = [
  { key: 'mage', name: 'Mage', armor: 'cloth', specs: [{ key: 'fire', name: 'Fire', role: 'rdps' }, { key: 'frost', name: 'Frost', role: 'rdps' }] },
  { key: 'paladin', name: 'Paladin', armor: 'plate', specs: [{ key: 'holy', name: 'Holy', role: 'healer' }, { key: 'protection', name: 'Protection', role: 'tank' }] },
  { key: 'shaman', name: 'Shaman', armor: 'mail', specs: [{ key: 'elemental', name: 'Elemental', role: 'rdps' }] },
];

const price = (id: string, kind: string, name: string, eu: number, us: number, more: object = {}) => ({
  id, kind, name, description: `What ${name} gives`, price_eu: eu, price_us: us, price_kr: 0, price_tw: 0, is_active: true, ...more,
});
export const PRICES = [
  price('p-vip', 'seat', 'VIP', 1200000, 1100000), price('p-shared', 'seat', 'Shared loot', 400000, 0),
  price('p-old', 'seat', 'Old type', 300000, 0, { is_active: false }), price('p-item', 'item', 'Voidheart', 200000, 150000),
];
const ABYSS = {
  id: '00000000-0000-4000-8000-000000000091', name: 'The Venomous Abyss Heroic', description: 'Eight bosses', image_url: null,
  estimated_minutes: 150,
};
export const RAID = {
  ...ABYSS, category: 'RAID', plain_description: null, price_eu: 400000, price_us: 1100000, price_kr: 0, price_tw: 0, is_active: true,
  sort_order: 1, default_boosters_required: 1, role_template: null, game_id: 'wow', created_at: '2026-12-01T10:00:00', options: [],
  game: null, raid_max_players: 30, raid_prices: PRICES,
};

const DAY = 86_400_000;
/** So many days from now, at 19:00 UTC, as the API writes it. */
export const inDays = (days: number, hour = 19) => `${new Date(Date.now() + days * DAY).toISOString().slice(0, 10)}T${String(hour).padStart(2, '0')}:00:00`;

export const RUN = {
  number: 12, name: 'RUN-12', status: 'scheduled', region: 'eu', armor: 'plate', faction: 'both', leader_faction: null as string | null, gets_in: {} as Record<string, string>,
  service: ABYSS, start_at: inDays(9), cancel_until: inDays(8),
  sales_close_at: inDays(9, 17), seats: 8, seats_left: 6, boosters: 20, sales: 'open', sale: null as null | { name: string; ends_at: string },
  sells: [
    { id: 'l-1', kind: 'seat', name: 'VIP', description: 'What VIP gives', price: 1200000, full_price: 1200000, left: 2 },
    { id: 'l-2', kind: 'seat', name: 'Shared loot', description: 'What Shared loot gives', price: 400000, full_price: 400000, left: 6 },
    { id: 'l-3', kind: 'item', name: 'Voidheart', description: 'What Voidheart gives', price: 200000, full_price: 200000, left: 0 },
  ],
};

export const ADMIN_RUN = {
  number: 12, name: 'RUN-12', status: 'scheduled', version: 3, region: 'eu', armor: 'plate' as string | null, faction: 'both', service: ABYSS,
  start_at: RUN.start_at, cancel_until: RUN.cancel_until, sales_close_at: RUN.sales_close_at, seats: 8, boosters: 20,
  roles: { tank: 2, healer: 4, mdps: 6, rdps: 8 }, leader_extra_bp: 500, boosters_rate_bp: 6500,
  leader: { user_id: 'b-1', name: 'Ana', character_class: 'paladin', spec: 'protection', problem: null as string | null },
  sells: [
    { id: 'l-1', raid_price_id: 'p-vip' as string | null, kind: 'seat', name: 'VIP', description: '', price: 1200000, max_sold: 2 as number | null, taken: 0 },
    { id: 'l-3', raid_price_id: 'p-item', kind: 'item', name: 'Voidheart', description: '', price: 200000, max_sold: 1, taken: 0 },
  ],
  seats_taken: 0, spots_taken: 1, bought: false, signed_up: false,
};

export const FORM = {
  raids: [{ id: ABYSS.id, name: ABYSS.name, raid_max_players: 30, raid_prices: PRICES }], boosters: [{ id: 'b-1', name: 'Ana' }, { id: 'b-2', name: 'Bea' }],
  boosters_rate_bp: 6500,
};
export const ABYSS_NAME = ABYSS.name;

// ------------------------------------------------------------------------------ who boosts in a run (services/raid_crew.py)

export const MY_SIGNUP = {
  character_name: 'Mago', character_realm: 'Draenor', character_class: 'mage', spec: 'fire', killed_bosses: false, note: 'Frost too', status: 'applied',
  faction: 'horde' as string | null,
};
export const RUN_FOR_BOOSTER = {
  run: RUN, leader: 'Ana' as string | null, leader_extra_bp: null as number | null, spots_taken: 2, armor_filled: 1 as number | null,
  roles: [
    { role: 'tank', filled: 2, needed: 2 }, { role: 'healer', filled: 0, needed: 4 }, { role: 'mdps', filled: 0, needed: 6 },
    { role: 'rdps', filled: 0, needed: 8 },
  ],
  pay: { sold: 2, seats: 8, share: 154375, leader: null as number | null }, me: null as null | typeof MY_SIGNUP, is_leader: false, waiting: null as number | null,
};
export const member = (booster_id: string, name: string, more: object = {}) => ({
  booster_id, name, character_name: 'Cruzada', character_realm: 'Draenor', character_class: 'paladin', spec: 'protection', role: 'tank', armor: 'plate',
  is_leader: false, faction: 'horde' as string | null, ...more,
});
export const row = (booster_id: string, name: string, more: object = {}) => ({
  ...member(booster_id, name), status: 'accepted', killed_bosses: false, note: '', problem: null, warnings: [], other_faction: null, ...more,
});
export const CREW = {
  ...RUN_FOR_BOOSTER, my_character: null as null | { name: string; realm: string; faction?: string | null }, cannot_sign_up: null as string | null, can_manage: false,
  can_choose_leader: false, crew: null as null | object[], customers: null as null | object[], table: null as null | object[],
};
export const THRALL = {
  seat_id: 'o-9', character_name: 'Thrall', character_realm: 'Draenor', character_class: 'shaman', armor: 'mail', seat: 'VIP', item: 'Voidheart',
  faction: 'horde', other_faction: null as string | null,
};
/** As the leader reads it. The admins read what the leader earns too, and nobody else does. */
export const TABLE = {
  ...CREW, leader_extra_bp: 500, pay: { ...CREW.pay, leader: 316875 }, is_leader: true, can_manage: true, waiting: 1, me: { ...MY_SIGNUP, status: 'accepted' }, customers: [THRALL],
  crew: [member('b-1', 'Ana', { is_leader: true }), member('b-3', 'Cruz')], table: [
    row('b-2', 'Bea', {
      status: 'applied', character_class: 'mage', spec: 'fire', role: 'rdps', armor: 'cloth', killed_bosses: true, note: 'Frost too',
      warnings: ['Wears cloth, in a run of plate'],
    }),
    row('b-1', 'Ana', { is_leader: true }), row('b-3', 'Cruz', { problem: 'Their account is suspended' }), row('b-4', 'Dana', { status: 'declined' }),
  ],
};
