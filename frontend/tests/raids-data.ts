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
  number: 12, name: 'RUN-12', status: 'scheduled', region: 'eu', armor: 'plate', service: ABYSS, start_at: inDays(9), cancel_until: inDays(8),
  sales_close_at: inDays(9, 17), seats: 8, seats_left: 6, boosters: 20, sales: 'coming_soon', sale: null as null | { name: string; ends_at: string },
  sells: [
    { id: 'l-1', kind: 'seat', name: 'VIP', description: 'What VIP gives', price: 1200000, full_price: 1200000, left: 2 },
    { id: 'l-2', kind: 'seat', name: 'Shared loot', description: 'What Shared loot gives', price: 400000, full_price: 400000, left: 6 },
    { id: 'l-3', kind: 'item', name: 'Voidheart', description: 'What Voidheart gives', price: 200000, full_price: 200000, left: 0 },
  ],
};

export const ADMIN_RUN = {
  number: 12, name: 'RUN-12', status: 'scheduled', version: 3, region: 'eu', armor: 'plate' as string | null, service: ABYSS,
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
