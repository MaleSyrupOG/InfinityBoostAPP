import { expect, test, type Page } from '@playwright/test';
import { fitsTheScreen, isOnTheScreen, open } from './shop';

/** What a booster says that they boost: in Settings, in the question of their panel, and what an admin corrects in Users. The API is mocked:
 *  what it does with it is in backend/tests/test_specialties.py, and the menu of Discord in bot/tests/test_specialties.py. */

const LONG = 'Ñandúàéîõü'.repeat(4).slice(0, 32);  // the longest name that Discord takes
const PERSON = {
  id: 'p-1', discord_id: '900000000000000011', discord_username: LONG, discord_avatar: null, is_guild_member: true, is_banned: false, is_available: true,
  has_seen_walkthrough: true, email: 'one@example.com', battle_tag: null, email_order_updates: true, wow_roles: [], total_completed: 0,
  average_rating: null, advertiser_tier: 'bronze', total_advertised_gold: 0, admin_permissions: null, is_owner: false, created_at: '2026-12-01T10:00:00',
};
const BOOSTER = { ...PERSON, role: 'booster', roles: ['customer', 'booster'] };
const FOR_BOOSTERS = {
  '/orders/queue': [], '/orders/recommended': [], '/orders/rolling/active': [], '/orders/assigned': [], '/raids/crew': [], '/booster/raids': [],
  'GET /orders/': { orders: [], total: 0, page: 1, page_size: 20 },
  '/orders/my-earnings': { pending_earnings: 0, on_its_way: 0, confirmed_earnings: 0, lifetime_earnings: 0 }, '/orders/my-completed': { jobs: [], total: 0, page: 1, page_size: 10 },
};
const SAVES = 'PUT /booster/specialties';
const ALL = ['Mythic+', 'Raids', 'PvP', 'Leveling', 'Achievements'];
const ALL_IN_ORDER = ['mythic_plus', 'raid', 'pvp', 'leveling', 'achievement'];

/** Opens a page as a booster. The API keeps what they say, and `refuses` says that it does not. Returns what the page sent, and how to say
 *  something else in Discord. */
async function asBooster(page: Page, path: string, said: string[] | null | undefined, { user = BOOSTER, refuses = false }: { user?: object; refuses?: boolean } = {}) {
  let now = said;
  const { asked } = await open(page, path, { user, answers: {
    ...FOR_BOOSTERS,
    '/auth/me': () => ({ json: { ...user, ...(now === undefined ? {} : { said_specialties: now }) } }),
    [SAVES]: ({ specialties }) => {
      if (refuses) return { status: 500, json: { detail: 'Internal server error' } };
      now = specialties;
      return { json: { specialties } };
    },
  } });
  return Object.assign(
    () => asked.filter((one) => `${one.method} ${one.path}` === SAVES).map((one) => one.body), { inDiscord: (...words: string[]) => { now = words; } },
  );
}
const section = (page: Page) => page.getByRole('region', { name: 'What You Boost', exact: true });  // the question has these words too
const question = (page: Page) => page.getByRole('region', { name: 'Say What You Boost' });
const chosen = (page: Page) => section(page).getByRole('checkbox', { checked: true });

// ------------------------------------------------------------------------------------------------ Settings

test('Settings has what they said already chosen, and saves what they choose', async ({ page }) => {
  const saved = await asBooster(page, '/settings', ['raid']);
  await expect(section(page).getByRole('checkbox')).toHaveCount(5);
  for (const name of ALL) await expect(section(page).getByRole('checkbox', { name })).toBeChecked({ checked: name === 'Raids' });
  await expect(section(page)).toContainText('Admins see this when they choose a booster for an order, and it is on your public profile.');

  await section(page).getByText('Mythic+').click();
  await page.getByRole('button', { name: 'Save Changes' }).click();

  await expect(page.getByText('Settings saved')).toBeVisible();
  expect(saved()).toEqual([{ specialties: ['raid', 'mythic_plus'] }]);

  for (const name of ['Mythic+', 'Raids']) await section(page).getByText(name).click();
  await page.getByRole('button', { name: 'Save Changes' }).click();
  await expect.poll(saved).toEqual([{ specialties: ['raid', 'mythic_plus'] }, { specialties: [] }]);
});

test('Settings has the four roles of a booster, with theirs already chosen', async ({ page }) => {
  await asBooster(page, '/settings', [], { user: { ...BOOSTER, wow_roles: ['tank', 'healer'] } });
  await expect(page.getByRole('heading', { name: 'WoW Roles' })).toBeVisible();
  for (const [name, checked] of [['Tank', true], ['Healer', true], ['Melee DPS', false], ['Ranged DPS', false]] as const) await expect(page.getByRole('checkbox', { name })).toBeChecked({ checked });
});

for (const [who, said, user] of [
  ['said it, because Discord or an admin can have changed it since', ['raid'], BOOSTER], ['was never asked, who has not answered', null, BOOSTER],
  ['is an admin and was never asked', null, { ...PERSON, role: 'admin', roles: ['customer', 'admin'] }],
] as const) {
  test(`in Settings, a new email says nothing of what they boost for whoever ${who}`, async ({ page }) => {
    const saved = await asBooster(page, '/settings', said && [...said], { user });
    await page.getByPlaceholder('your@email.com').fill('two@example.com');
    await page.getByRole('button', { name: 'Save Changes' }).click();

    await expect(page.getByText('Settings saved')).toBeVisible();
    expect(saved()).toEqual([]);
    if (user !== BOOSTER) return;
    await page.goto('/booster/queue');
    await expect(page.getByRole('heading', { name: 'No Orders Available' })).toBeVisible();
    await expect(question(page)).toHaveCount(said ? 0 : 1);  // it still asks
  });
}

for (const [how, path, clicks] of [['came from the question', '/settings#specialties', 0], ['took off the one that they chose', '/settings', 2]] as const) {
  test(`whoever ${how} and saves none of them says that they do not say it`, async ({ page }) => {
    const saved = await asBooster(page, path, null);
    for (let n = 0; n < clicks; n++) await section(page).getByText('Raids').click();
    await expect(chosen(page)).toHaveCount(0);
    await page.getByRole('button', { name: 'Save Changes' }).click();

    await expect(page.getByText('Settings saved')).toBeVisible();
    expect(saved()).toEqual([{ specialties: [] }]);
  });
}

for (const [before, path] of [[null, '/settings#specialties'], [['raid'], '/settings']] as const) {
  test(`a page that is open since before does not undo what they say in Discord (${before ?? 'nothing'} then)`, async ({ page }) => {
    const saved = await asBooster(page, path, before && [...before]);
    await expect(chosen(page)).toHaveCount(before?.length ?? 0);
    saved.inDiscord('pvp');

    for (const email of ['two@example.com', 'three@example.com']) {
      await page.getByPlaceholder('your@email.com').fill(email);
      await page.getByRole('button', { name: 'Save Changes' }).click();
      await expect(section(page).getByRole('checkbox', { name: 'PvP' })).toBeChecked();  // it is read again once it is saved
      await expect(chosen(page)).toHaveCount(1);
    }
    expect(saved()).toEqual([]);
  });
}

test('Settings does not say that it is saved if it is not', async ({ page }) => {
  await asBooster(page, '/settings', ['raid'], { refuses: true });
  await section(page).getByText('PvP').click();
  await page.getByRole('button', { name: 'Save Changes' }).click();

  await expect(page.getByText('Failed to save settings. Please try again.')).toBeVisible();
  await expect(page.getByText('Settings saved')).toHaveCount(0);
  await expect(chosen(page)).toHaveCount(2);  // what they chose is there, to try again
});

test('whoever does not boost is not asked in Settings', async ({ page }) => {
  await asBooster(page, '/settings', null, { user: { ...PERSON, role: 'customer', roles: ['customer'] } });
  await expect(page.getByPlaceholder('your@email.com')).toBeVisible();
  await expect(section(page)).toHaveCount(0);
});

// ------------------------------------------------------------------------------------------------ their panel

for (const width of [320, 390, 768, 1366]) {
  test(`the panel asks whoever never said it, and takes them to the place at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 700 });
    await asBooster(page, '/booster/queue', null);

    await isOnTheScreen(question(page));
    expect(await fitsTheScreen(page)).toBe(true);
    await question(page).getByRole('link', { name: 'Choose' }).focus();
    await page.keyboard.press('Enter');

    await expect(page).toHaveURL('/settings#specialties');
    await isOnTheScreen(section(page));
    await expect(section(page).getByRole('checkbox').first()).toBeFocused();
    await expect(section(page).getByRole('checkbox', { checked: true })).toHaveCount(0);
    expect(await fitsTheScreen(page)).toBe(true);
    // The longest word leaves room for its box
    const boxes = await section(page).getByRole('checkbox').evaluateAll((all) => all.map((one) => one.getBoundingClientRect().width));
    expect(boxes).toEqual([20, 20, 20, 20, 20]);
  });
}

for (const other of ['/booster/orders', '/booster/earnings', '/booster/raids']) {
  test(`it is asked in one page, which is not ${other}`, async ({ page }) => {
    await asBooster(page, other, null);
    await expect(page.getByRole('main').getByRole('heading').first()).toBeVisible();
    await expect(question(page)).toHaveCount(0);
  });
}

test('it is not asked any more once they answer that they do not say it', async ({ page }) => {
  const saved = await asBooster(page, '/booster/queue', null);
  await expect(question(page)).toHaveCount(1);
  await question(page).getByRole('button', { name: 'I would rather not say it' }).click();

  await expect(question(page)).toHaveCount(0);
  expect(saved()).toEqual([{ specialties: [] }]);
  await page.reload();
  await expect(page.getByRole('heading', { name: 'No Orders Available' })).toBeVisible();
  await expect(question(page)).toHaveCount(0);
});

test('an answer that was not saved is asked again', async ({ page }) => {
  await asBooster(page, '/booster/queue', null, { refuses: true });
  await question(page).getByRole('button', { name: 'I would rather not say it' }).click();

  await expect(page.getByText('Your answer could not be saved. Please try again.')).toBeVisible();
  await expect(question(page).getByRole('button', { name: 'I would rather not say it' })).toBeEnabled();
});

for (const [who, said, user] of [
  ['said it', ['pvp'], BOOSTER], ['does not say it', [], BOOSTER], ['is an admin and does not boost', null, { ...PERSON, role: 'admin', roles: ['customer', 'admin'] }],
] as const) {
  test(`whoever ${who} is not asked`, async ({ page }) => {
    await asBooster(page, '/booster/queue', said && [...said], { user });
    await expect(page.getByRole('heading', { name: 'No Orders Available' })).toBeVisible();
    await expect(question(page)).toHaveCount(0);
  });
}

// ------------------------------------------------------------------------------------------------ Users

const ADMIN = { ...PERSON, id: 'a-1', discord_username: 'Boss', role: 'admin', roles: ['customer', 'admin'], admin_permissions: ['MANAGE_USERS'] };
const theirs = (page: Page) => page.getByRole('region', { name: 'What They Boost' });

/** The API keeps what the admin corrects, unless it answers `refusal`. Returns what was sent, and how the booster says something else in Discord. */
async function inUsers(page: Page, person: object, refusal?: { status: number; json: object }) {
  let now = person;
  const { asked } = await open(page, '/admin/people/users', { user: ADMIN, answers: {
    '/admin/users': () => ({ json: [now] }),
    'PATCH /admin/users/p-1': ({ specialties }) => {
      if (refusal) return refusal;
      now = { ...now, said_specialties: ALL_IN_ORDER.filter((one) => specialties.includes(one)) };
      return { json: now };
    },
  } });
  await page.getByText(LONG, { exact: true }).click();  // a row, or a card on a phone
  return Object.assign(
    () => asked.filter((one) => one.method === 'PATCH').map((one) => one.body),
    { inDiscord: (...words: string[]) => { now = { ...now, said_specialties: words }; } },
  );
}

for (const width of [390, 1366]) {
  test(`an admin reads what a booster says that they boost, and corrects it at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 800 });
    const sent = await inUsers(page, { ...BOOSTER, said_specialties: ['raid', 'pvp'] });
    for (const name of ALL) await expect(theirs(page).getByRole('checkbox', { name })).toBeChecked({ checked: ['Raids', 'PvP'].includes(name) });

    await theirs(page).getByText('PvP').click();

    await expect(page.getByText('What they boost is updated')).toBeVisible();
    await expect(theirs(page).getByRole('checkbox', { name: 'PvP' })).not.toBeChecked();
    expect(sent()).toEqual([{ specialties: ['raid'] }]);
    expect(await fitsTheScreen(page)).toBe(true);
  });
}

for (const [what, click, sends, shows] of [
  ['gives one', 'Leveling', ['raid', 'pvp', 'leveling'], ['Raids', 'PvP', 'Leveling']], ['takes one away', 'Raids', ['pvp'], ['PvP']],
] as const) {
  test(`an admin who ${what} keeps what the booster has said since the list was read`, async ({ page }) => {
    const sent = await inUsers(page, { ...BOOSTER, said_specialties: ['raid'] });
    await expect(theirs(page).getByRole('checkbox', { checked: true })).toHaveCount(1);
    sent.inDiscord('raid', 'pvp');
    const read = page.waitForRequest((request) => new URL(request.url()).pathname === '/admin/users');

    await theirs(page).getByText(click).click();
    expect(new URL((await read).url()).searchParams.get('role')).toBe('booster');  // not every account of the website for one word

    await expect(page.getByText('What they boost is updated')).toBeVisible();
    expect(sent()).toEqual([{ specialties: sends }]);
    for (const name of ALL) await expect(theirs(page).getByRole('checkbox', { name })).toBeChecked({ checked: (shows as readonly string[]).includes(name) });
  });
}

test('a correction that is refused says why, and changes nothing', async ({ page }) => {
  await inUsers(page, { ...BOOSTER, said_specialties: ['raid'] }, { status: 400, json: { detail: 'They are not a booster. Give them the Booster role first' } });
  await theirs(page).getByText('Raids').click();

  await expect(page.getByText('They are not a booster. Give them the Booster role first')).toBeVisible();
  await expect(theirs(page).getByRole('checkbox', { name: 'Raids' })).toBeChecked();
});

for (const [what, said, reads] of [['nobody has asked', null, 'They have not said it yet.'], ['does not say it', [], 'They do not say it.']] as const) {
  test(`the panel of somebody who ${what} says so`, async ({ page }) => {
    await inUsers(page, { ...BOOSTER, said_specialties: said && [...said] });
    await expect(theirs(page)).toContainText(reads);
    await expect(theirs(page).getByRole('checkbox', { checked: true })).toHaveCount(0);
  });
}

test('it is not there for who does not boost, and only the owner corrects an admin', async ({ page }) => {
  await inUsers(page, { ...PERSON, role: 'customer', roles: ['customer'], said_specialties: null });
  await expect(page.getByText('In the Discord Server', { exact: true })).toBeVisible();
  await expect(theirs(page)).toHaveCount(0);

  await inUsers(page, { ...PERSON, role: 'admin', roles: ['customer', 'admin', 'booster'], is_owner: true, said_specialties: ['pvp', 'raid'] });
  await expect(theirs(page)).toContainText('Raids, PvP');
  await expect(theirs(page).getByRole('checkbox')).toHaveCount(0);
});
