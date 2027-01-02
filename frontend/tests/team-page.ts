import { expect, type Page, type WebSocketRoute } from '@playwright/test';
import { goTo } from './shop';

/** An order with a team, and the page of somebody who opens it. The API is mocked. */

export const ORDER = {
  id: '00000000-0000-4000-8000-000000000070', order_number: 'WOW-7', verification_code: 'PAY-ABC123', customer_id: 'user-1',
  booster_id: 'booster-1', advertiser_id: null, service_id: 'service-1', service_name: 'Heroic Raid', status: 'confirmed',
  total_gold: 100000, needs_price: false, paid_with_balance: false, gold_paid: 100000, character_name: 'Thrall',
  character_realm: 'Illidan', character_class: null, faction: 'horde', region: 'eu', notes: null, selected_options: null,
  discord_channel_id: null, created_at: '2026-12-26T10:00:00', updated_at: '2026-12-26T10:00:00', completed_at: null,
  payment_submitted_at: null, payment_rejection_reason: null, roll_ends_at: null, roll_count: 0, roll_winner_id: 'booster-1',
  assembly_status: 'assembling', assembly_timeout_at: null, required_boosters: 5, my_payout: 13000,
  role_template_override: { tank: 1, healer: 1, mdps: 2, rdps: 1 }, current_step: null, version: 1, reorder_from_id: null,
  order_boosters: [{
    id: 'place-1', order_id: '00000000-0000-4000-8000-000000000070', booster_id: 'booster-1', role: 'lead', plays: 'tank',
    status: 'active', payout_amount: null, payment_status: 'unpaid', booster_discord_username: 'Ana',
    booster_discord_avatar: null, invited_at: '2026-12-26T10:00:00', accepted_at: '2026-12-26T10:00:00',
    completed_at: null, invitation_expires_at: null,
  }],
};
export const TEAM_PATH = `/orders/${ORDER.id}/team`;

export const inMinutes = (minutes: number) => new Date(Date.now() + minutes * 60_000).toISOString().replace('Z', '000');
const person = (role: string) => ({
  id: `${role}-1`, discord_id: '900000000000000002', discord_username: role === 'admin' ? 'Boss' : 'Ana', discord_avatar: null,
  role, roles: [...new Set(['customer', role])], is_owner: role === 'admin', is_guild_member: true,
  is_banned: false, has_seen_walkthrough: true,
});

export const member = (id: string, name: string, plays: string | null, more: object = {}) => ({
  id, name, role: plays, plays, status: 'accepted', mine: false, delivery: null, problem: null, ...more,
});
export const LEADER = member('place-1', 'Ana', 'tank', { role: 'lead', status: 'active' });
export const team = (more: object = {}) => ({
  leader: true, manager: true, admin: false, deadline: null, required: 5, status: 'assembling', free: { healer: 1, mdps: 2, rdps: 1 },
  candidates: [
    { id: 'booster-2', name: 'Bea', available: true, roles: ['healer'], open_orders: 0 },
    { id: 'booster-3', name: 'Cid', available: false, roles: [], open_orders: 1 },
    { id: 'booster-4', name: 'Dan', available: true, roles: [], open_orders: 2 },
  ],
  members: [{ ...LEADER, mine: true }], ...more,
});

type Sent = { path: string; body: unknown };

/** Opens a page as somebody with this role. `api.team` is what the API says of the team from then on.
 *  `before` adds other answers of the API, that go before these ones. */
export async function open(page: Page, role: string, path: string, more: {
  team?: object; answers?: Record<string, unknown>; before?: () => Promise<void>;
} = {}) {
  const api = { team: team(more.team), unread: 1 };
  const sent: Sent[] = [];
  let socket: WebSocketRoute | undefined;
  await page.routeWebSocket('**/ws/orders', (ws) => { ws.onMessage(() => { socket = ws; }); });
  await page.addInitScript(() => localStorage.setItem('token', 'fake-jwt-token'));
  await page.route((url) => url.origin === 'http://localhost:8000', async (route) => {
    const request = route.request();
    const { pathname } = new URL(request.url());
    if (request.method() === 'POST') {
      sent.push({ path: pathname, body: request.postDataJSON() });
      await route.fulfill({ json: { id: 'place-9', status: 'invited' } });
      return;
    }
    const answers: Record<string, unknown> = {
      '/auth/me': person(role), '/notifications/unread-count': { unread_count: api.unread }, [TEAM_PATH]: api.team,
      '/orders/': { orders: [ORDER], total: 1, page: 1, page_size: 20 }, [`/orders/${ORDER.id}`]: ORDER,
      '/orders/my-completed': { jobs: [], total: 0, page: 1, page_size: 10 }, ...more.answers,
    };
    await route.fulfill({ json: answers[pathname] ?? [] });
  });
  await more.before?.();
  await goTo(page, path);
  await expect.poll(() => socket !== undefined).toBe(true);
  return { api, sent, send: (message: object) => socket!.send(JSON.stringify(message)) };
}

export const popups = (page: Page) => page.locator('[data-sonner-toast]');
export const popup = (page: Page, text: string | RegExp) => popups(page).filter({ hasText: text });

/** The team in the page of the orders of a booster. */
export const panel = async (page: Page) => {
  await page.getByText('WOW-7', { exact: true }).first().click();
  return page.getByRole('region', { name: 'Order team' });
};
