import { expect, test, type Page } from '@playwright/test';
import { LEADER, ORDER, TEAM_PATH, inMinutes, member, open, panel, popup } from './team-page';

/** A team that can recover: more time, fewer boosters, another leader and a replacement. The API is mocked. */

const ORDER_PATH = `/orders/${ORDER.id}`;
const PAGE = `/admin${ORDER_PATH}`;
const AS_ADMIN = { leader: false, manager: true, admin: true };
const BEA = member('place-2', 'Bea', 'healer', { booster_id: 'booster-2' });
const TEAM = [{ ...LEADER, booster_id: 'booster-1' }, BEA];
const FREE = { mdps: 2, rdps: 1 };
const region = (page: Page) => page.getByRole('region', { name: 'Order team' });
const admin = (page: Page, team: object = {}, order: object = {}, answers: object = {}) => open(page, 'admin', PAGE, {
  team: { ...AS_ADMIN, members: TEAM, free: FREE, ...team }, answers: { [`/orders/${ORDER.id}`]: { ...ORDER, ...order }, ...answers },
});
const playing = { status: 'in_progress', assembly_status: 'in_progress', current_step: 'preparing' };
/** An admin who boosts, and is not the owner. */
const HELPER = { '/auth/me': { id: 'admin-1', discord_id: '9', discord_username: 'Boss', discord_avatar: null, role: 'admin', roles: ['customer', 'booster', 'admin'], is_owner: false,
  admin_permissions: ['MANAGE_ORDERS'], is_guild_member: true, is_banned: false, has_seen_walkthrough: true } };

test.describe('The time to complete a team', () => {
  test('is on the panel, and it says when it is over without a reload', async ({ page }) => {
    await page.clock.install();
    await open(page, 'booster', '/booster/orders', { team: { deadline: inMinutes(0.1), members: TEAM, free: FREE } });
    const section = await panel(page);

    await expect(section.getByRole('timer')).toHaveText(/^0:0\d$/);
    await expect(section).not.toContainText('ran out');

    await page.clock.runFor(8_000);

    await expect(section).toContainText(
      'The time to complete the team ran out. An admin can give more time, change the leader or let it start with fewer.');
    await expect(section.getByRole('timer')).toHaveCount(0);
  });

  test('is not there when nobody is missing', async ({ page }) => {
    await open(page, 'booster', '/booster/orders', { team: { status: 'ready', deadline: null, members: TEAM, required: 2 } });
    const section = await panel(page);

    await expect(section.getByText('Ready', { exact: true })).toBeVisible();
    await expect(section.getByRole('timer')).toHaveCount(0);
  });

  test('is not extended by its leader', async ({ page }) => {
    await open(page, 'booster', '/booster/orders', { team: { deadline: inMinutes(-1), members: TEAM } });
    const section = await panel(page);

    await expect(section).toContainText('ran out');
    await expect(section.getByRole('group', { name: 'Admin actions' })).toHaveCount(0);
  });

  test('an admin gives more', async ({ page }) => {
    const { sent } = await admin(page, { deadline: inMinutes(-1) });

    await expect(region(page)).toContainText('The time to complete the team ran out. Choose how it goes on.');
    await region(page).getByLabel('Give More Time').selectOption('60');

    await expect.poll(() => sent).toEqual([{ path: `/admin${ORDER_PATH}/assembly/extend-timeout`, body: { minutes: 60 } }]);
    await expect(popup(page, 'The team has 60 more minutes')).toBeVisible();
  });
});

test.describe('A team that starts with fewer', () => {
  test('is asked before, with who shares the gold', async ({ page }) => {
    const { sent } = await admin(page, { deadline: inMinutes(10) });

    await region(page).getByRole('button', { name: 'Start With Fewer' }).click();
    const question = page.getByRole('alertdialog', { name: 'Start With Fewer' });
    await expect(question).toContainText('Let the team start with 2 boosters instead of 5? The gold is split among them');
    expect(sent).toEqual([]);
    await question.getByRole('button', { name: 'Let Them Start' }).click();

    await expect.poll(() => sent.map(({ path }) => path)).toEqual([`/admin${ORDER_PATH}/assembly/partial-approve`]);
  });

  test('is for another admin, if they are in it: they would share the gold among fewer', async ({ page }) => {
    const members = [TEAM[0], member('place-2', 'Boss', 'healer', { booster_id: 'admin-1', mine: true })];
    await admin(page, { deadline: inMinutes(10), members }, {}, HELPER);

    await expect(region(page)).toContainText('You are in this team: another admin, or the owner, lets it start with fewer.');
    await expect(region(page).getByRole('button', { name: 'Start With Fewer' })).toHaveCount(0);
    // Nor do they take the place of its leader
    await region(page).getByRole('button', { name: 'Change Leader' }).click();
    const form = page.getByRole('form', { name: 'Change leader' });
    await expect(form.getByRole('option', { name: /Boss/ })).toHaveCount(0);
    await expect(form.getByRole('option', { name: /Cid/ })).toHaveCount(1);
    await expect(form.getByLabel('New leader')).toHaveAccessibleDescription('If it is you, another admin, or the owner, chooses you.');
  });

  test('has two boosters at least', async ({ page }) => {
    await admin(page, { members: [LEADER, member('place-2', 'Bea', 'healer', { status: 'invited' })] });

    await expect(region(page).getByRole('button', { name: 'Change Leader' })).toBeVisible();
    await expect(region(page).getByRole('button', { name: 'Start With Fewer' })).toHaveCount(0);
  });
});

test('an admin who takes the place of somebody is invited by another one, and the menu says so', async ({ page }) => {
  const why = 'Somebody was in this team before: its leader, or another admin, invites you';
  await admin(page, { cannot_join: why }, {}, HELPER);
  const menu = region(page).getByRole('combobox', { name: 'Booster', exact: true });
  await expect(menu).toHaveAccessibleDescription(`${why}.`);

  await page.unrouteAll({ behavior: 'ignoreErrors' });
  await admin(page, { cannot_join: null }, {}, HELPER);
  await expect(menu).toHaveAccessibleDescription('');
});

test.describe('Another leader', () => {
  for (const [name, order] of [['before the start', {}], ['after the start', playing]] as const) {
    test(`is somebody of the team, who keeps their role: ${name}`, async ({ page }) => {
      const { sent } = await admin(page, {}, order);
      await region(page).getByRole('button', { name: 'Change Leader' }).click();
      const form = page.getByRole('form', { name: 'Change leader' });

      await form.getByLabel('New leader').selectOption('booster-2');
      await expect(form.getByLabel('Role of the new leader')).toHaveCount(0);
      await form.getByRole('button', { name: 'Change Leader' }).click();
      const question = page.getByRole('alertdialog', { name: 'Change Leader' });
      await expect(question).toContainText('Bea leads the team from now on. Ana is out of it and is not paid for this order.');
      await expect(question.getByText(/starts again when it is complete/)).toHaveCount(name === 'after the start' ? 1 : 0);
      await question.getByRole('button', { name: 'Change Leader' }).click();

      await expect.poll(() => sent).toEqual([{ path: `${TEAM_PATH}/leader`, body: { booster_id: 'booster-2', role: null } }]);
    });
  }

  test('is somebody else, with the role of the old one or one that is free', async ({ page }) => {
    const { sent } = await admin(page);
    await region(page).getByRole('button', { name: 'Change Leader' }).click();
    const form = page.getByRole('form', { name: 'Change leader' });
    await expect(form.getByLabel('New leader').locator('optgroup')).toHaveCount(2);

    await form.getByLabel('New leader').selectOption('booster-3');
    expect(await form.getByLabel('Role of the new leader').locator('option').allTextContents())
      .toEqual(['Tank, like Ana', 'Melee DPS', 'Ranged DPS']);
    await form.getByLabel('Role of the new leader').selectOption('mdps');
    await form.getByRole('button', { name: 'Change Leader' }).click();
    await page.getByRole('alertdialog').getByRole('button', { name: 'Change Leader' }).click();

    await expect.poll(() => sent).toEqual([{ path: `${TEAM_PATH}/leader`, body: { booster_id: 'booster-3', role: 'mdps' } }]);
    await expect(form).toHaveCount(0);
  });

  test('is found by name', async ({ page }) => {
    const asked: string[] = [];
    page.on('request', (request) => { if (request.url().includes('/team?')) asked.push(new URL(request.url()).search); });
    await admin(page, { status: 'ready' }, { assembly_status: 'ready' });
    await region(page).getByRole('button', { name: 'Change Leader' }).click();

    await page.getByRole('form', { name: 'Change leader' }).getByLabel('Search boosters').fill('Cid');

    await expect.poll(() => asked).toContain('?search=Cid');
  });

  test('is found while the list still loads', async ({ page }) => {
    await admin(page, {}, playing);
    await page.route((url) => url.pathname === TEAM_PATH && !!url.searchParams.get('search'), async (route) => {
      await new Promise((resolve) => setTimeout(resolve, 1_000));
      await route.fallback();
    });
    await region(page).getByRole('button', { name: 'Change Leader' }).click();
    const input = page.getByRole('form', { name: 'Change leader' }).getByLabel('Search boosters');
    const asked = page.waitForRequest((request) => request.url().endsWith('search=Ci'));

    await input.pressSequentially('Ci');
    await asked;
    await page.keyboard.type('d');

    await expect(input).toBeFocused();
    await expect(input).toHaveValue('Cid');
  });

  test('is not somebody who left the list meanwhile', async ({ page }) => {
    const { api, send } = await admin(page);
    await region(page).getByRole('button', { name: 'Change Leader' }).click();
    const form = page.getByRole('form', { name: 'Change leader' });
    await form.getByLabel('New leader').selectOption('booster-3');
    await expect(form.getByRole('button', { name: 'Change Leader' })).toBeEnabled();

    api.team = { ...api.team, candidates: [] };
    send({ type: 'team_update', data: { order_id: ORDER.id } });

    await expect(form.getByRole('button', { name: 'Change Leader' })).toBeDisabled();
  });

  test('reads what they have to do', async ({ page }) => {
    for (const [missing, text] of [
      [0, 'You lead order WOW-7. The team is complete: start it when everybody is ready.'],
      [2, 'You lead order WOW-7. Invite 2 more boosters to start it.'],
    ] as const) {
      const { send } = await open(page, 'booster', '/booster/queue');
      send({ type: 'team_lead', data: { order_id: ORDER.id, order_number: 'WOW-7', required_boosters: 5, missing } });
      await expect(popup(page, 'WOW-7')).toContainText(text);
    }
  });
});

test('Another order does not show the team of the one before', async ({ page }) => {
  const other = { ...ORDER, id: ORDER.id.replace(/70$/, '71'), order_number: 'WOW-8' };
  await open(page, 'booster', '/booster/orders', {
    team: { members: TEAM }, answers: { '/orders/': { orders: [ORDER, other], total: 2, page: 1, page_size: 20 } },
  });
  await page.route(`**/orders/${other.id}/team?*`, () => { /* it never answers */ });
  await expect(await panel(page)).toContainText('Bea');

  await page.getByText('WOW-8', { exact: true }).first().click();

  await expect(page.getByText('Loading team...')).toBeVisible();
  await expect(region(page)).toHaveCount(0);
});

test.describe('Somebody is replaced after the start', () => {
  test('by an admin, who reads what it means', async ({ page }) => {
    const { sent } = await admin(page, {}, playing);

    await region(page).getByRole('button', { name: 'Remove' }).click();
    const question = page.getByRole('alertdialog', { name: 'Remove Booster' });
    await expect(question).toContainText(
      'Remove Bea? They are not paid for this order. It goes back to building its team, and starts again when somebody takes their place.');
    await question.getByRole('button', { name: 'Remove' }).click();

    await expect.poll(() => sent.map(({ path }) => path)).toEqual([`${TEAM_PATH}/place-2/remove`]);
    // It invites nobody until then.
    await expect(region(page).getByRole('combobox', { name: 'Booster', exact: true })).toHaveCount(0);
  });

  test('not by the leader', async ({ page }) => {
    await open(page, 'booster', '/booster/orders', {
      team: { members: [{ ...LEADER, mine: true }, BEA] },
      answers: { '/orders/': { orders: [{ ...ORDER, ...playing }], total: 1, page: 1, page_size: 20 } },
    });
    const section = await panel(page);

    await expect(section).toContainText('Bea');
    await expect(section.getByRole('button')).toHaveCount(0);
  });
});

test('Whoever cannot play any more is on the panel, and the team does not start', async ({ page }) => {
  const problem = 'Their account is suspended: take them out of the team';
  await open(page, 'booster', '/booster/orders', { team: { status: 'ready', required: 2, members: [LEADER, { ...BEA, problem }] } });
  const section = await panel(page);

  await expect(section.getByText(problem)).toBeVisible();
  await expect(section.getByRole('button', { name: 'Start Team' })).toBeDisabled();
  await expect(section.getByRole('button', { name: 'Remove' })).toBeEnabled();
});

test.describe('The progress of an order with a team', () => {
  const TRACKING = {
    order_id: ORDER.id, order_number: 'WOW-7', current_step: 'preparing', step_name: 'Preparing', step_description: '',
    step_order: 2, total_steps: 7, step_updated_at: null, started_at: null, estimated_completion: null, service_name: 'Heroic Raid',
  };
  const as = (page: Page, id: string) => open(page, 'booster', '/booster/orders', {
    team: { leader: id === 'booster-1', manager: false, members: TEAM },
    answers: {
      '/orders/': { orders: [{ ...ORDER, ...playing, booster_id: id === 'booster-1' ? 'booster-1' : 'booster-9' }], total: 1, page: 1, page_size: 20 },
      [`/orders/${ORDER.id}/tracking`]: TRACKING, [`/orders/${ORDER.id}/screenshots`]: [],
    },
  });

  test('is moved by the leader', async ({ page }) => {
    await as(page, 'booster-1');
    await panel(page);

    await expect(page.getByRole('heading', { name: /Update Progress/ })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Advance to: Boosting' })).toBeVisible();
  });

  test('is moved by an admin, from the page of the order', async ({ page }) => {
    const moved: unknown[] = [];
    await admin(page, {}, playing);
    await page.route(`**/orders/${ORDER.id}/tracking`, async (route) => {
      moved.push(route.request().method(), route.request().postDataJSON());
      await route.fulfill({ json: {} });
    });

    await page.getByRole('button', { name: 'Advance to: Boosting' }).click();

    await expect(page.getByText('Stage changed to Boosting')).toBeVisible();
    expect(moved).toEqual(['PATCH', { step: 'in_progress' }]);
  });

  for (const [when, order] of [
    ['before the start', {}], ['at the last stage, which Complete ends', { ...playing, current_step: 'waiting_completion' }],
  ] as const) {
    test(`is not moved ${when}`, async ({ page }) => {
      await admin(page, {}, order);

      await expect(page.getByRole('button', { name: 'Change Status' })).toBeVisible();
      await expect(page.getByRole('button', { name: /Advance to/ })).toHaveCount(0);
    });
  }

  test('is read by the rest of the team, who add screenshots', async ({ page }) => {
    await as(page, 'booster-2');
    await panel(page);

    await expect(page.getByText('CURRENT', { exact: true })).toBeVisible();
    await expect(page.getByText('The leader of the team moves the stages.')).toBeVisible();
    await expect(page.getByRole('button', { name: /Advance to/ })).toHaveCount(0);
    await expect(page.getByText('Screenshots (0/20)')).toBeVisible();
    await expect(page.locator('#screenshot-upload')).toBeAttached();
  });
});

test.describe('The page of an admin offers what a team can do', () => {
  const targets = (page: Page) => page.getByLabel('New Status').getByRole('option').allTextContents();

  test('in Change Status', async ({ page }) => {
    await admin(page);
    await page.getByRole('button', { name: 'Change Status' }).click();
    expect(await targets(page)).toEqual(['Choose the new status', 'Pending', 'Cancelled']);
  });

  test('in Change Status, once it plays', async ({ page }) => {
    await admin(page, {}, playing);
    await page.getByRole('button', { name: 'Change Status' }).click();
    expect(await targets(page)).toEqual(['Choose the new status', 'Pending', 'Confirmed', 'Completed', 'Cancelled']);
  });

  test('and says the real reason of a refusal', async ({ page }) => {
    await admin(page, {}, playing);
    const reason = 'The order has a payout already';
    await page.route(`**/admin${ORDER_PATH}/override-status`, (route) => route.fulfill({ status: 409, json: { detail: reason } }));
    await page.getByRole('button', { name: 'Change Status' }).click();
    await page.getByLabel('New Status').selectOption('completed');
    await page.getByLabel('Reason').fill('It is done');
    await page.locator('form').getByRole('button', { name: 'Change Status' }).click();
    await page.getByRole('alertdialog').getByRole('button', { name: 'Change Status' }).click();

    await expect(page.getByText(reason)).toBeVisible();
    await expect(page.getByText(/modified by another admin/)).toHaveCount(0);
  });

  test('in Partly Done, where to replace somebody', async ({ page }) => {
    await admin(page, {}, playing);
    await page.getByRole('button', { name: 'Partly Done' }).click();

    await expect(page.getByRole('radio')).toHaveCount(2);
    await expect(page.getByText('Reassign to Another Booster')).toHaveCount(0);
    await expect(page.getByText('To replace somebody or change the leader, use the team of this order.')).toBeVisible();
  });
});

test('A cancelled order does not say that its team is being built', async ({ page }) => {
  // From before a cancellation closed the team.
  await admin(page, {}, { status: 'cancelled', assembly_status: 'assembling', assembly_timeout_at: inMinutes(-5) });

  await expect(page.getByText('Cancelled').first()).toBeVisible();
  await expect(page.getByText('Assembling', { exact: true })).toHaveCount(0);
  await expect(page.getByText(/ran out|Timeout/)).toHaveCount(0);
});

test('The admin actions fit on a phone', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await admin(page, { deadline: inMinutes(-1) });
  await region(page).getByRole('button', { name: 'Change Leader' }).click();
  await region(page).getByLabel('New leader').selectOption('booster-3');

  expect(await region(page).evaluate((element) => element.scrollWidth <= element.clientWidth)).toBe(true);
});
