import { expect, test } from '@playwright/test';
import { LEADER, ORDER, TEAM_PATH, inMinutes, member, open, panel, popup, popups } from './team-page';

/** An invitation to a team: whoever is invited finds out, and whoever invites knows if it arrived. The API is mocked. */

const invitation = (more: object = {}) => ({
  type: 'team_invitation', data: {
    order_id: ORDER.id, order_number: 'WOW-7', invitation_id: 'place-2', invited_by: 'Ana', role: 'healer',
    invitation_expires_at: inMinutes(12), ...more,
  },
});
const teamUpdate = (more: object = {}) => ({ type: 'team_update', data: { order_id: ORDER.id, invitation_only: false, ...more } });

test.describe('Whoever is invited to a team', () => {
  test('reads who invites them, as what and until when, and the button opens their page', async ({ page }) => {
    const { api, send } = await open(page, 'booster', '/booster/queue');
    await expect(page.getByRole('button', { name: 'Notifications' })).toContainText('1');
    api.unread = 2;

    send(invitation());

    const notice = popup(page, 'WOW-7');
    await expect(notice).toContainText('Team Invitation');
    await expect(notice).toContainText(/Ana invites you to order WOW-7 as Healer.*1[12]:\d\d/);
    await expect(page.getByRole('button', { name: 'Notifications' })).toContainText('2');
    await notice.getByRole('button', { name: 'Review' }).click();
    await expect(page).toHaveURL('/booster/orders');
    await expect(popups(page)).toHaveCount(0);
  });

  test('keeps the pop-up while others answer, and loses it when theirs is over', async ({ page }) => {
    const { send } = await open(page, 'booster', '/booster/queue');
    send(invitation());
    await expect(popup(page, 'invites you')).toHaveCount(1);

    // What everybody in the staff hears when somebody else of the team answers in Discord: without a status.
    send({ type: 'order_update', data: { order_id: ORDER.id, order_number: 'WOW-7' } });
    send(teamUpdate({ ended_invitation: 'place-3' }));
    send(teamUpdate());
    await page.waitForTimeout(500);
    await expect(popup(page, 'invites you')).toHaveCount(1);

    send(teamUpdate({ ended_invitation: 'place-2' }));
    await expect(popup(page, 'invites you')).toHaveCount(0);
  });

  test('loses the pop-up on the way to My Orders, without its button', async ({ page }) => {
    const { send } = await open(page, 'booster', '/booster/queue');
    send(invitation());
    await expect(popup(page, 'invites you')).toHaveCount(1);

    await page.getByRole('link', { name: 'My Orders' }).click();

    await expect(page).toHaveURL('/booster/orders');
    await expect(popups(page)).toHaveCount(0);
  });

  test('loses the pop-up when the time runs out, even if no message says so', async ({ page }) => {
    await page.clock.install();
    const { send } = await open(page, 'booster', '/booster/queue');
    send(invitation({ invitation_expires_at: inMinutes(0.1) }));
    await expect(popup(page, 'invites you')).toHaveCount(1);

    await page.clock.runFor(8_000);

    await expect(popups(page)).toHaveCount(0);
  });

  test('reads in My Orders who invites them, and answers there', async ({ page }) => {
    const assigned = {
      ...ORDER, payout_amount: 13000, service_category: 'raid', estimated_minutes: 90, invitation_id: 'place-2',
      invitation_role: 'mdps', my_role: 'mdps', invited_by: 'Ana', invitation_expires_at: inMinutes(25),
    };
    const { sent } = await open(page, 'booster', '/booster/orders', { answers: { '/orders/assigned': [assigned], '/orders/': { orders: [], total: 0, page: 1, page_size: 100 } } });

    await page.getByText('WOW-7', { exact: true }).click();

    await expect(page.getByText('Ana invites you to the team.')).toBeVisible();
    await expect(page.locator('dl > div').filter({ hasText: 'Your Role' })).toHaveText('Your RoleMelee DPS');
    await page.getByRole('button', { name: 'Accept Invitation' }).first().click();
    await expect.poll(() => sent.map(({ path }) => path)).toEqual([`${TEAM_PATH}/place-2/accept`]);
  });
});

test('Whoever wins the roll of a team is told to build it', async ({ page }) => {
  const { send } = await open(page, 'booster', '/booster/queue');

  send({ type: 'team_lead', data: { order_id: ORDER.id, order_number: 'WOW-7', required_boosters: 5 } });

  const notice = popup(page, 'WOW-7');
  await expect(notice).toContainText('You lead order WOW-7. Invite 4 more boosters to start it.');
  await notice.getByRole('button', { name: 'Build Team' }).click();
  await expect(page).toHaveURL('/booster/orders');
  await expect(popups(page)).toHaveCount(0);
});

test.describe('The panel of the team', () => {
  test('counts the role of the leader and offers the ones that are free', async ({ page }) => {
    const { sent } = await open(page, 'booster', '/booster/orders');
    const section = await panel(page);

    await expect(section.getByRole('heading', { name: 'Team', exact: true })).toBeVisible();
    await expect(section.getByText('1 of 5 places taken', { exact: true })).toBeVisible();
    await expect(section.getByRole('heading', { name: 'Invite a Booster' })).toBeVisible();
    await expect(section).toContainText('Leader · Tank');
    await expect(section).toContainText('Still free: 1 Healer, 2 Melee DPS, 1 Ranged DPS');
    expect(await section.getByRole('combobox', { name: 'Role', exact: true }).locator('option').allTextContents())
      .toEqual(['Choose a role', 'Healer', 'Melee DPS', 'Ranged DPS']);

    await section.getByRole('combobox', { name: 'Booster', exact: true }).selectOption('booster-2');
    await section.getByRole('combobox', { name: 'Role', exact: true }).selectOption('healer');
    await section.getByRole('button', { name: 'Send Invitation' }).click();

    await expect.poll(() => sent).toEqual([{ path: `${TEAM_PATH}/invite`, body: { booster_id: 'booster-2', role: 'healer' } }]);
    await expect(popup(page, 'Invitation created. This panel says if it arrived in Discord.')).toBeVisible();
  });

  test('takes any role when the team does not ask for them', async ({ page }) => {
    await open(page, 'booster', '/booster/orders', { team: { free: null } });
    const section = await panel(page);

    await expect(section.getByRole('combobox', { name: 'Role', exact: true }).locator('option')).toHaveCount(5);
    await expect(section).not.toContainText('Still free');
  });

  test('warns that somebody is busy, and still invites them', async ({ page }) => {
    const { sent } = await open(page, 'booster', '/booster/orders');
    const section = await panel(page);

    await expect(section.getByRole('combobox', { name: 'Booster', exact: true }).locator('option'))
      .toHaveText(['Choose a booster', 'Bea · healer', 'Cid · unavailable · in 1 active order', 'Dan · in 2 active orders']);
    await section.getByRole('combobox', { name: 'Booster', exact: true }).selectOption('booster-4');
    await section.getByRole('combobox', { name: 'Role', exact: true }).selectOption('rdps');
    await expect(section.getByText('Dan is in 2 active orders now. You can invite them all the same.')).toBeVisible();
    await section.getByRole('button', { name: 'Send Invitation' }).click();
    await expect.poll(() => sent.length).toBe(1);
  });

  for (const [delivery, text] of [
    [null, 'Not sent in Discord yet. They can already answer in My Orders on the website.'],
    ['sent', 'Message sent in Discord.'],
    ['dm_closed', 'Their private messages are closed. Discord mentioned them in the orders channel, and they can answer in My Orders on the website.'],
    ['not_mentioned', 'Their private messages are closed, and Discord could not mention them. Tell them to answer in My Orders on the website.'],
    ['not_in_server', 'They are not in the Discord server. Ask them to join: the message is sent when they do.'],
    ['failed', 'Discord could not send the message. It is tried again, and they can answer in My Orders on the website.'],
  ] as const) {
    test(`says how an invitation went and what to do: ${delivery}`, async ({ page }) => {
      const guest = member('place-2', 'Bea', 'healer', { status: 'invited', delivery });
      const { sent } = await open(page, 'booster', '/booster/orders', { team: { members: [LEADER, guest], free: { mdps: 2, rdps: 1 } } });
      const section = await panel(page);

      await expect(section.getByText(text, { exact: true })).toBeVisible();

      await section.getByRole('button', { name: 'Withdraw' }).click();
      const question = page.getByRole('alertdialog', { name: 'Withdraw Invitation' });
      await expect(question).toContainText('Withdraw the invitation of Bea?');
      expect(sent).toEqual([]);
      await question.getByRole('button', { name: 'Withdraw' }).click();
      await expect.poll(() => sent.map(({ path }) => path)).toEqual([`${TEAM_PATH}/place-2/remove`]);
    });
  }

  test('builds nothing once the order goes on without it', async ({ page }) => {
    // An admin changed the status of the order by hand: the API takes nobody any more.
    await open(page, 'booster', '/booster/orders', { answers: {
      '/orders/': { orders: [{ ...ORDER, status: 'in_progress' }], total: 1, page: 1, page_size: 20 },
    }, team: { members: [{ ...LEADER, mine: true }, member('place-2', 'Bea', 'healer')] } });
    const section = await panel(page);

    await expect(section).toContainText('In Progress');
    await expect(section).toContainText('Bea');
    await expect(section.getByRole('button')).toHaveCount(0);
  });

  test('says nothing of the messages to whoever cannot do anything about it', async ({ page }) => {
    const guest = member('place-2', 'Bea', 'healer', { status: 'invited' });
    await open(page, 'booster', '/booster/orders', { team: { leader: false, manager: false, members: [LEADER, guest], candidates: [] } });
    const section = await panel(page);

    await expect(section).toContainText('Bea');
    await expect(section).not.toContainText('Discord yet');
    await expect(section.getByRole('button', { name: /Withdraw|Send Invitation/ })).toHaveCount(0);
  });

  test('fits on a phone', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    const guest = member('place-2', 'Bea', 'healer', { status: 'invited', delivery: 'dm_closed' });
    await open(page, 'booster', '/booster/orders', { team: { members: [LEADER, guest] } });
    const section = await panel(page);

    await expect(section.getByText(/private messages are closed/)).toBeVisible();
    expect(await section.evaluate((element) => element.scrollWidth <= element.clientWidth)).toBe(true);
  });
});

test.describe('An admin, from the page of the order', () => {
  const PAGE = `/admin/orders/${ORDER.id}`;
  const AS_ADMIN = { leader: false, manager: true };

  test('invites a booster and takes somebody out', async ({ page }) => {
    const mate = member('place-2', 'Bea', 'healer');
    const { sent } = await open(page, 'admin', PAGE, { team: { ...AS_ADMIN, members: [LEADER, mate], free: { mdps: 2, rdps: 1 } } });
    const section = page.getByRole('region', { name: 'Order team' });

    // In its narrow column every card holds its button.
    for (const card of await section.locator('div.rounded-lg').all()) {
      expect(await card.evaluate((element) => element.scrollWidth <= element.clientWidth)).toBe(true);
    }

    await section.getByRole('combobox', { name: 'Booster', exact: true }).selectOption('booster-3');
    await section.getByRole('combobox', { name: 'Role', exact: true }).selectOption('mdps');
    await section.getByRole('button', { name: 'Send Invitation' }).click();
    await expect.poll(() => sent[sent.length - 1]).toEqual({ path: `${TEAM_PATH}/invite`, body: { booster_id: 'booster-3', role: 'mdps' } });

    await section.getByRole('button', { name: 'Remove' }).click();
    await page.getByRole('alertdialog', { name: 'Remove Booster' }).getByRole('button', { name: 'Remove' }).click();
    await expect.poll(() => sent[sent.length - 1]?.path).toBe(`${TEAM_PATH}/place-2/remove`);
    // One list of the team, not two.
    await expect(page.getByRole('heading', { name: 'Team', exact: true })).toHaveCount(1);
  });

  test('does not start the team for its leader', async ({ page }) => {
    await open(page, 'admin', PAGE, { team: { ...AS_ADMIN, status: 'ready', required: 1, free: {}, candidates: [] } });
    const section = page.getByRole('region', { name: 'Order team' });

    await expect(section).toContainText('Waiting for the leader to start.');
    await expect(section.getByRole('button', { name: 'Start Team' })).toHaveCount(0);
  });

  for (const [status, assembly_status] of [
    ['completed', 'completed'], ['cancelled', null], ['cancelled', 'assembling'], ['pending', 'assembling'],
  ]) {
    test(`only reads the team of an order that takes nobody: ${status}, ${assembly_status}`, async ({ page }) => {
      await open(page, 'admin', PAGE, { answers: { [`/orders/${ORDER.id}`]: { ...ORDER, status, assembly_status } } });

      await expect(page.getByRole('heading', { name: 'Team', exact: true })).toBeVisible();
      await expect(page.getByText('Leader · Tank')).toBeVisible();
      await expect(page.getByRole('region', { name: 'Order team' })).toHaveCount(0);
    });
  }
});

test('The roll of a team offers the roles that it needs', async ({ page }) => {
  const rolling = { ...ORDER, status: 'rolling', booster_id: null, roll_winner_id: null, assembly_status: null, roll_ends_at: inMinutes(5) };
  const needs = { healer: 1, mdps: 4 };
  await open(page, 'booster', '/booster/queue', { answers: {
    '/orders/rolling/active': [{ ...rolling, role_template_override: needs }, { ...rolling, id: 'order-8', order_number: 'WOW-8', role_template_override: null }],
  } });
  const roles = page.getByRole('group', { name: 'Roll as' }).getByRole('button');

  await page.getByText('WOW-7', { exact: true }).click();
  await expect(roles).toHaveText(['Healer', 'Melee DPS']);
  await page.getByText('WOW-8', { exact: true }).click();
  await expect(roles).toHaveText(['Tank', 'Healer', 'Melee DPS', 'Ranged DPS']);
});
