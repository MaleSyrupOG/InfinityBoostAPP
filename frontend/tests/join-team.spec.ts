import { expect, test, type Page } from '@playwright/test';
import { ASKS, CHOICES, hintOf, kindsOf, otherThan, say, WORDS, type Asked, type Choice, type Kind } from '../src/utils/applications';
import { BUYER, fitsTheScreen, isOnTheScreen, open, SCREENS } from './shop';

/** One page to be a booster, an advertiser or both: three choices that open the same form in the same place. The bot asks and says the same
 *  (bot/tests/test_apply_form.py). The answers are the ones of backend/tests/test_one_form.py. */

const OPEN = { state: 'open', applied_at: null, answered_at: null };
const WAITS = { state: 'waiting', applied_at: '2026-12-20T10:00:00', answered_at: null };
const REFUSED = { state: 'refused', applied_at: '2026-12-10T10:00:00', answered_at: '2026-12-21T10:00:00' };
const HAS_ROLE = { state: 'has_role', applied_at: null, answered_at: null };
const RATES = [
  { tier: 'bronze', name: 'Bronze', rate_display: '15%', how_to_reach: 'From the start' },
  { tier: 'silver', name: 'Silver', rate_display: '20%', how_to_reach: '10 completed orders in 30 days, with a completion rate of 80%' },
];
const CONFIG = { booster_earnings_rate: 0.65, schedule_max_days: 60, advertiser_rates: RATES };
const COMMON = {
  character_name: 'Thráll', character_realm: "Mal'Ganis", region: 'EU', experience_description: 'Ten years of keys and raids', hours_per_week: 12,
};
const RIO = 'https://raider.io/characters/eu/malganis/Thrall';
const PARTS = {
  booster: { specialties: ['mythic_plus', 'raid'], raiderio_url: RIO, warcraftlogs_url: null },
  advertiser: { languages: ['English', 'Gaeilge'], previous_communities: 'Dawn', why_join: 'I know a lot of people who buy' },
};
const SIZES = { ...SCREENS, 'a tablet': { width: 768, height: 1024 } };

type States = Partial<Record<Kind, object>>;
interface Asks { states?: States; user?: object | null; answers?: Parameters<typeof open>[2] extends infer T ? T extends { answers?: infer A } ? A : never : never }

/** The API says the states that there are now, and saves what it takes. `send` answers in place of it. */
async function join(page: Page, path: string, { states = {}, user = BUYER, answers = {} }: Asks = {}) {
  const now: Record<Kind, object> = { booster: OPEN, advertiser: OPEN, ...states };
  const { asked } = await open(page, path, { user, answers: {
    '/config': CONFIG, '/applications/mine': () => ({ json: now }),
    'POST /applications': (body) => {
      const saved = Object.fromEntries(KINDS_OF(body).map((kind) => {
        now[kind] = WAITS;
        return [kind, { id: `a-${kind}`, status: 'pending', created_at: WAITS.applied_at }];
      }));
      return { json: { booster: null, advertiser: null, ...saved } };
    },
    ...answers,
  } });
  return { now, sent: () => asked.filter(({ method, path: to }) => method === 'POST' && to === '/applications').map(({ body }) => body) };
}
const KINDS_OF = (body: Record<string, unknown>) => (['booster', 'advertiser'] as const).filter((kind) => body[kind]);

const choice = (page: Page, one: Choice) => page.getByRole('radio', { name: WORDS[one], exact: true });
const form = (page: Page) => page.getByRole('form');
const button = (page: Page, one: Choice) => form(page).getByRole('button', { name: one === 'both' ? WORDS.send_both : WORDS.send, exact: true });
const box = (page: Page, name: Asked) => form(page).getByRole(name === 'hours_per_week' ? 'spinbutton' : 'textbox', { name: WORDS[name], exact: true });
/** The place where the form is, and what is said in place of it. */
const frame = (page: Page) => page.getByRole('region', { name: 'Your application' });
const about = (page: Page) => page.getByRole('complementary');

async function writeWhatBothAsk(page: Page) {
  await box(page, 'character_name').fill(COMMON.character_name);
  await box(page, 'character_realm').fill(COMMON.character_realm);
  await form(page).getByRole('radio', { name: 'EU', exact: true }).check();
  await box(page, 'experience_description').fill(COMMON.experience_description);
  await box(page, 'hours_per_week').fill(String(COMMON.hours_per_week));
}
async function writeThePartOf(page: Page, kind: Kind) {
  if (kind === 'booster') {
    await form(page).getByRole('checkbox', { name: 'Mythic+', exact: true }).check();
    await form(page).getByRole('checkbox', { name: 'Raids', exact: true }).check();
    await box(page, 'raiderio_url').fill(RIO);
  } else {
    await box(page, 'languages').fill('English,  Gaeilge ,');
    await box(page, 'previous_communities').fill('Dawn');
    await box(page, 'why_join').fill(PARTS.advertiser.why_join);
  }
}
async function write(page: Page, one: Choice) {
  await writeWhatBothAsk(page);
  for (const kind of kindsOf(one)) await writeThePartOf(page, kind);
}
const bodyOf = (one: Choice) => ({ ...COMMON, booster: null, advertiser: null, ...Object.fromEntries(kindsOf(one).map((kind) => [kind, PARTS[kind]])) });

/** All that is asked and cannot be empty, in the order of the form. The bot says the same (LEFT in bot/tests/test_apply_form.py). */
const ABOUT_IS_LEFT = 'Main Character, Realm, Region, Experience, Hours a Week';
const LEFT: Record<Choice, string> = {
  booster: `${ABOUT_IS_LEFT}, Specialties`, advertiser: `${ABOUT_IS_LEFT}, Languages, Why You Want to Join`, both: `${ABOUT_IS_LEFT}, Specialties, Languages, Why You Want to Join`,
};
const missing = (page: Page) => form(page).getByText(/^Still missing/);

// ------------------------------------------------------------------------------------------------ the three choices

for (const [screen, size] of Object.entries(SIZES)) {
  test(`the three choices open the same form in the same place, with nothing chosen, on ${screen}`, async ({ page }) => {
    await page.setViewportSize(size);
    await join(page, '/join-team');
    await expect(page.getByRole('heading', { level: 1, name: WORDS.title })).toBeVisible();
    await expect(page.getByRole('radio', { checked: true })).toHaveCount(0);
    await expect(form(page)).toHaveCount(0);

    const places: object[] = [];
    for (const one of CHOICES) {
      await choice(page, one).check();
      await expect(page).toHaveURL(`/join-team?as=${one}`);
      // At once: nothing else is pressed, and it begins on the screen
      await expect(box(page, 'character_name')).toBeInViewport();
      const place = await form(page).boundingBox();
      places.push({ x: place!.x, y: Math.round(place!.y), width: place!.width });

      // The same questions, in the same order as Discord, and the same button
      const asks = [...ASKS.about, ...kindsOf(one).flatMap((kind) => [...ASKS[kind]])].map((name) => WORDS[name]);
      const labels = await form(page).locator('label[for], legend').allTextContents();
      expect(labels.map((label) => label.replace('*', '').trim())).toEqual(asks);
      await expect(form(page).getByRole('heading')).toHaveText([WORDS.about_part, ...kindsOf(one).map((kind) => WORDS[`${kind}_part`])]);
      await expect(form(page).getByRole('button')).toHaveText([one === 'both' ? WORDS.send_both : WORDS.send]);
      // Nothing is chosen for them, and it says what is missing
      await expect(form(page).getByRole('radio', { checked: true })).toHaveCount(0);
      await expect(form(page).getByRole('checkbox', { checked: true })).toHaveCount(0);
      expect(await form(page).locator('input:not([type=radio]):not([type=checkbox]), textarea').evaluateAll((all) => all.map((each) => (each as HTMLInputElement).value).join(''))).toBe('');
      await expect(missing(page)).toHaveText(say('left', { names: LEFT[one] }));
      await expect(button(page, one)).toBeDisabled();
      expect(await fitsTheScreen(page)).toBe(true);
    }
    expect(places).toEqual([places[0], places[0], places[0]]);
  });
}

for (const one of CHOICES) {
  test(`${one}: it is sent once, with what was written, and it says what comes next`, async ({ page }) => {
    const { sent } = await join(page, `/join-team?as=${one}`);
    await expect(choice(page, one)).toBeChecked();
    await write(page, one);
    await expect(missing(page)).toHaveCount(0);
    await button(page, one).click();

    const done = frame(page).getByRole('heading', { name: one === 'both' ? WORDS.sent_both : WORDS.sent, exact: true });
    await expect(done).toBeInViewport();
    await expect(done).toBeFocused();
    await expect(frame(page).getByRole('listitem')).toHaveText([one === 'both' ? WORDS.next_1_both : WORDS.next_1, WORDS.next_2, WORDS.next_3]);
    await expect(form(page)).toHaveCount(0);
    expect(sent()).toEqual([bodyOf(one)]);
    // Coming back, it waits
    await page.reload();
    for (const kind of kindsOf(one)) await expect(frame(page).getByRole('heading', { name: say('waiting', { kind }) })).toBeVisible();
    await expect(form(page)).toHaveCount(0);
  });
}

test('it says what is missing until nothing is, and the browser what does not fit in a box', async ({ page }) => {
  const { sent } = await join(page, '/join-team?as=advertiser');
  await writeWhatBothAsk(page);
  await expect(missing(page)).toHaveText('Still missing: Languages, Why You Want to Join');
  await expect(button(page, 'advertiser')).toHaveAccessibleDescription('Still missing: Languages, Why You Want to Join');
  await box(page, 'languages').fill('English');
  await box(page, 'why_join').fill('   ');  // that says nothing
  await expect(missing(page)).toHaveText('Still missing: Why You Want to Join');
  await expect(button(page, 'advertiser')).toBeDisabled();

  await box(page, 'why_join').pressSequentially('I do');
  await expect(missing(page)).toHaveCount(0);
  await button(page, 'advertiser').click();
  await expect(box(page, 'why_join')).toBeFocused();
  expect(await box(page, 'why_join').evaluate((one) => (one as HTMLTextAreaElement).validity.tooShort)).toBe(true);
  expect(sent()).toEqual([]);
});

test('changing the choice keeps what was written', async ({ page }) => {
  const { sent } = await join(page, '/join-team?as=advertiser');
  await write(page, 'advertiser');
  await choice(page, 'booster').check();
  await expect(box(page, 'character_name')).toHaveValue(COMMON.character_name);
  await expect(form(page).getByRole('radio', { name: 'EU', exact: true })).toBeChecked();
  await writeThePartOf(page, 'booster');
  await choice(page, 'both').check();

  await expect(box(page, 'why_join')).toHaveValue(PARTS.advertiser.why_join);
  await expect(form(page).getByRole('checkbox', { name: 'Raids', exact: true })).toBeChecked();
  await button(page, 'both').click();

  await expect(frame(page).getByRole('heading', { name: WORDS.sent_both })).toBeVisible();
  expect(sent()).toEqual([bodyOf('both')]);
});

test('the address of Become an Advertiser opens that choice, with the rest of it', async ({ page }) => {
  await join(page, '/become-advertiser?utm_source=discord');

  await expect(page).toHaveURL('/join-team?utm_source=discord&as=advertiser');
  await expect(choice(page, 'advertiser')).toBeChecked();
  await expect(form(page)).toBeVisible();
});

test('an address with a choice that there is not opens the page with none', async ({ page }) => {
  await join(page, '/join-team?as=admin');

  await expect(page.getByRole('radio')).toHaveCount(3);
  await expect(page.getByRole('radio', { checked: true })).toHaveCount(0);
  await expect(frame(page)).toHaveCount(0);
});

for (const one of CHOICES) {
  test(`${one}: what they earn, how it works and the questions are next to it`, async ({ page }) => {
    await join(page, `/join-team?as=${one}`, { user: null });
    const kinds = kindsOf(one), said = about(page);

    await expect(said.getByRole('heading', { level: 2 })).toHaveText([WORDS.earn, WORDS.steps, WORDS.questions]);
    if (kinds.includes('booster')) await expect(said).toContainText(say('booster_earns', { rate: '65%' }));
    if (kinds.includes('advertiser')) {
      await expect(said.getByRole('table', { name: WORDS.earn }).getByRole('row')).toHaveText(['TierCommissionRequirements', ...RATES.map((rate) => `${rate.name}${rate.rate_display}${rate.how_to_reach}`)]);
    }
    const steps = {
      booster: [WORDS.step_send, WORDS.booster_2, WORDS.booster_3, WORDS.step_gold], advertiser: [WORDS.step_send, WORDS.advertiser_2, WORDS.advertiser_3, WORDS.step_gold],
    };
    await expect(said.locator('ol')).toHaveCount(kinds.length);
    for (const [n, kind] of kinds.entries()) await expect(said.locator('ol').nth(n).getByRole('listitem')).toHaveText(steps[kind]);
    await expect(said.locator('dt')).toHaveText([WORDS.hours_question, ...kinds.map((kind) => WORDS[`${kind}_question`])]);
    await expect(page.getByRole('main')).not.toContainText(/week(ly)? via|weekly|forums|trade chat|wherever you hang out|communities\./i);
  });
}

test('without the rates it guesses nothing', async ({ page }) => {
  await join(page, '/join-team?as=both', { user: null, answers: { '/config': () => ({ status: 500, json: {} }) } });

  await expect(about(page)).toContainText(say('booster_earns', { rate: WORDS.some }));
  await expect(about(page)).toContainText(say('advertiser_earns', { rate: WORDS.some }));
  await expect(about(page)).not.toContainText('%');
  await expect(about(page).getByRole('table', { name: WORDS.earn })).toHaveCount(0);
});

// ------------------------------------------------------------------------------------------------ who cannot send it

for (const one of CHOICES) {
  test(`${one}: who is signed out signs in, and comes back to that choice`, async ({ page }) => {
    await page.route('https://discord.com/**', (route) => route.fulfill({ contentType: 'text/html', body: 'Discord asks' }));
    await join(page, '/join-team', { user: null, answers: {
      '/auth/oauth-state': { state: 'nonce-1' }, 'POST /auth/discord': { access_token: 'token', refresh_token: 'again', user: BUYER },
    } });
    await choice(page, one).check();
    await expect(frame(page).getByRole('heading', { name: 'Sign In First' })).toBeVisible();
    await expect(form(page)).toHaveCount(0);
    await expect(page.locator('meta[name="robots"]').last()).toHaveAttribute('content', 'index, follow');  // the page is for everybody

    await frame(page).getByRole('button', { name: 'Sign in with Discord' }).click();
    await expect(page).toHaveURL(/^https:\/\/discord\.com\/api\/oauth2\/authorize\?.*state=nonce-1/);
    await page.route('http://localhost:8000/auth/me', (route) => route.fulfill({ json: BUYER }));
    await page.goto('/auth/callback?code=code&state=nonce-1');

    await expect(page).toHaveURL(`/join-team?as=${one}`);
    await expect(choice(page, one)).toBeChecked();
    await expect(form(page)).toBeVisible();
  });

  test(`${one}: who is not in the Discord server joins it, and goes on`, async ({ page }) => {
    let user = { ...BUYER, is_guild_member: false };
    await join(page, `/join-team?as=${one}`, { user, answers: { '/auth/me': () => ({ json: user }) } });

    await expect(frame(page).getByRole('heading', { name: WORDS.outside })).toBeVisible();
    await expect(frame(page)).toContainText(WORDS.outside_text);
    await expect(frame(page).getByRole('link', { name: WORDS.outside_link })).toHaveAttribute('href', /^https:\/\/discord\.gg\//);
    await expect(form(page)).toHaveCount(0);
    await expect(choice(page, one)).toBeChecked();  // the choices are still there
    const joined = frame(page).getByRole('button', { name: WORDS.outside_button });
    await joined.click();
    await expect(frame(page).getByRole('status')).toHaveText(WORDS.outside_still);
    user = BUYER;
    await joined.click();
    await expect(form(page)).toBeVisible();
  });
}

test('if it cannot be read whether they have joined, it says that, and not that they have not', async ({ page }) => {
  let me: { status?: number; json: object } = { json: { ...BUYER, is_guild_member: false } };
  await join(page, '/join-team?as=booster', { answers: { '/auth/me': () => me } });
  const joined = frame(page).getByRole('button', { name: WORDS.outside_button }), said = frame(page).getByRole('status');
  await expect(joined).toBeVisible();

  for (const status of [500, 429]) {
    me = { status, json: {} };
    await joined.click();
    await expect(said).toHaveText("We couldn't load your account. Please try again.");
    me = { json: { ...BUYER, is_guild_member: false } };
    await joined.click();
    await expect(said).toHaveText(WORDS.outside_still);
  }
  me = { json: BUYER };
  await joined.click();
  await expect(form(page)).toBeVisible();
});

test('only this page is open to who is not in the Discord server, also with a bar at the end of its address', async ({ page }) => {
  const user = { ...BUYER, is_guild_member: false }, wall = page.getByRole('heading', { level: 1, name: WORDS.outside });
  await join(page, '/services', { user });
  await expect(wall).toBeVisible();

  await join(page, '/join-team/?as=booster', { user });
  await expect(choice(page, 'booster')).toBeChecked();
  await expect(frame(page).getByRole('heading', { name: WORDS.outside })).toBeVisible();
  await expect(wall).toHaveCount(0);
});

for (const [kind, title] of [['booster', 'Available Orders'], ['advertiser', 'My Orders']] as const) {
  test(`${kind}: whoever got the role while the page was open goes to their dashboard`, async ({ page }) => {
    let user: object = BUYER;  // what the page read when it was opened
    await join(page, `/join-team?as=${kind}`, { states: { [kind]: HAS_ROLE }, answers: { '/auth/me': () => ({ json: user }) } });
    const dashboard = frame(page).getByRole('link', { name: WORDS[`${kind}_dashboard`] });
    await expect(dashboard).toBeVisible();
    user = { ...BUYER, role: kind, roles: ['customer', kind] };
    await dashboard.click();

    await expect(page.getByRole('main').getByRole('heading', { name: title, exact: true })).toBeVisible();
    await expect(page).toHaveURL(new RegExp(`/${kind}/`));
  });
}

/** What is read of each one in the frame, for each state. */
const HEADINGS: [string, object, (kind: Kind) => string][] = [
  ['waits', WAITS, (kind) => say('waiting', { kind })],
  ['is theirs already', HAS_ROLE, (kind) => say('has_role', { kind })],
];
for (const kind of ['booster', 'advertiser'] as const) {
  const other = otherThan(kind);
  for (const [what, state, heading] of HEADINGS) {
    test(`the one of ${kind} ${what}: it says so, and the other can be asked for`, async ({ page }) => {
      const { sent } = await join(page, `/join-team?as=${kind}`, { states: { [kind]: state } });

      await expect(frame(page).getByRole('heading')).toHaveText([heading(kind)]);
      await expect(frame(page)).toContainText(state === WAITS ? say('waiting_text', { kind, day: 'Dec 20, 2026' }) : WORDS.has_role_text);
      if (state === HAS_ROLE) await expect(frame(page).getByRole('link', { name: WORDS[`${kind}_dashboard`] })).toHaveAttribute('href', `/${kind}`);
      await expect(form(page)).toHaveCount(0);
      await expect(frame(page)).toContainText(say('other', { kind: other }));
      await frame(page).getByRole('button', { name: say('other_button', { kind: other }) }).click();

      await expect(choice(page, other)).toBeChecked();
      await write(page, other);
      await button(page, other).click();
      await expect(frame(page).getByRole('heading', { name: WORDS.sent })).toBeVisible();
      expect(sent()).toEqual([bodyOf(other)]);
    });

    test(`both, and the one of ${kind} ${what}: it says which, and sends the other only if they say so`, async ({ page }) => {
      const { sent } = await join(page, '/join-team?as=both', { states: { [kind]: state } });

      await expect(frame(page).getByRole('heading')).toHaveText([heading(kind)]);
      await expect(frame(page)).toContainText(say('only', { kind: other }));
      await expect(form(page)).toHaveCount(0);
      await frame(page).getByRole('button', { name: say('only_button', { kind: other }) }).click();

      await expect(page).toHaveURL(`/join-team?as=${other}`);
      await expect(form(page)).toBeVisible();
      await expect(frame(page)).toBeFocused();  // the button that they pressed is gone
      expect(sent()).toEqual([]);
      await write(page, other);
      await button(page, other).click();
      await expect(frame(page).getByRole('heading', { name: WORDS.sent })).toBeVisible();
      expect(sent()).toEqual([bodyOf(other)]);
    });
  }

  test(`the one of ${kind} was refused: it says when, and that they can ask again now`, async ({ page }) => {
    for (const one of [kind, 'both'] as const) {
      const { sent } = await join(page, `/join-team?as=${one}`, { states: { [kind]: REFUSED } });

      await expect(frame(page).getByRole('note')).toHaveText([`${say('refused', { kind })}${say('refused_text', { day: 'Dec 21, 2026' })}`]);
      await write(page, one);
      await button(page, one).click();
      await expect(frame(page).getByRole('heading', { name: one === 'both' ? WORDS.sent_both : WORDS.sent })).toBeVisible();
      expect(sent()).toEqual([bodyOf(one)]);
    }
  });
}

test('with nothing left to ask for, it says the two and offers nothing', async ({ page }) => {
  for (const states of [{ booster: HAS_ROLE, advertiser: HAS_ROLE }, { booster: HAS_ROLE, advertiser: WAITS }]) {
    for (const one of CHOICES) {
      await join(page, `/join-team?as=${one}`, { states });
      const said = { booster: say('has_role', { kind: 'booster' }), advertiser: say(states.advertiser === WAITS ? 'waiting' : 'has_role', { kind: 'advertiser' }) };
      await expect(frame(page).getByRole('heading')).toHaveText(kindsOf(one).map((kind) => said[kind]));
      await expect(frame(page).getByRole('button')).toHaveCount(0);
      await expect(form(page)).toHaveCount(0);
    }
  }
});

test('if the states cannot be read, it says so and asks again', async ({ page }) => {
  let fails = true;
  await join(page, '/join-team?as=both', { answers: { '/applications/mine': () => (fails ? { status: 500, json: {} } : { json: { booster: OPEN, advertiser: OPEN } }) } });
  await expect(frame(page).getByRole('alert')).toContainText(WORDS.unread);
  await expect(form(page)).toHaveCount(0);

  fails = false;
  await frame(page).getByRole('button', { name: 'Try again' }).click();
  await expect(form(page)).toBeVisible();
});

// ------------------------------------------------------------------------------------------------ what the API refuses

test('somebody reads what is wrong in their application, corrects it and sends it again', async ({ page }) => {
  // What FastAPI answers to a field with a wrong value: a list, and not a text. It took the page down
  const answers = [{ status: 422, json: { detail: [{ type: 'value_error', loc: ['body', 'booster', 'raiderio_url'], msg: 'Value error, URL domain must be one of: raider.io' }] } }];
  const { sent } = await join(page, '/join-team?as=both', { answers: {
    'POST /applications': () => answers.shift() ?? { json: { booster: { created_at: WAITS.applied_at }, advertiser: { created_at: WAITS.applied_at } } },
  } });
  await write(page, 'both');
  await box(page, 'raiderio_url').fill('example.com/x');  // https:// can be missing, so the browser does not stop it
  await button(page, 'both').click();

  await expect(form(page).getByRole('alert')).toHaveText('URL domain must be one of: raider.io');
  await isOnTheScreen(form(page).getByRole('alert'));
  await expect(box(page, 'why_join')).toHaveValue(PARTS.advertiser.why_join);
  await box(page, 'raiderio_url').fill(RIO);
  await button(page, 'both').click();

  await expect(frame(page).getByRole('heading', { name: WORDS.sent_both })).toBeVisible();
  expect(sent().map((body) => body.booster.raiderio_url)).toEqual(['example.com/x', RIO]);
});

test('one that was sent from Discord meanwhile: it says which, and what was written stays', async ({ page }) => {
  const { now, sent } = await join(page, '/join-team?as=both', { answers: {
    'POST /applications': (body) => (body.booster ? (() => {
      now.booster = WAITS;
      return { status: 400, json: { detail: 'Your booster application waits for an answer already. Nothing was sent: you can still apply only as an advertiser' } };
    })() : { json: { booster: null, advertiser: { created_at: WAITS.applied_at } } }),
  } });
  await write(page, 'both');
  await button(page, 'both').click();

  await expect(frame(page).getByRole('heading')).toHaveText([say('waiting', { kind: 'booster' })]);
  await frame(page).getByRole('button', { name: say('only_button', { kind: 'advertiser' }) }).click();
  await expect(box(page, 'why_join')).toHaveValue(PARTS.advertiser.why_join);
  await button(page, 'advertiser').click();
  await expect(frame(page).getByRole('heading', { name: WORDS.sent })).toBeVisible();
  expect(sent().map((body) => [!!body.booster, !!body.advertiser])).toEqual([[true, true], [false, true]]);
});

for (const [name, answer, shown] of [
  // The rules of the library do not say what they are about
  ['the field that is wrong', { status: 422, json: { detail: [{ type: 'int_type', loc: ['body', 'hours_per_week'], msg: 'Input should be a valid integer' }] } }, 'hours_per_week: Input should be a valid integer'],
  ['that it failed when there is no reason', { status: 502, json: {} }, WORDS.failed],
] as const) {
  test(`the form shows ${name}`, async ({ page }) => {
    await join(page, '/join-team?as=advertiser', { answers: { 'POST /applications': () => answer } });
    await write(page, 'advertiser');
    await button(page, 'advertiser').click();

    await expect(form(page).getByRole('alert')).toHaveText(shown);
    await choice(page, 'booster').check();
    await expect(form(page).getByRole('alert')).toHaveCount(0);  // it was of what they sent, and not of this one
  });
}

test('a text that is too short or too long is not sent', async ({ page }) => {
  const { sent } = await join(page, '/join-team?as=advertiser');
  await write(page, 'advertiser');
  for (const name of ['experience_description', 'why_join'] as const) {
    await box(page, name).fill('');
    await box(page, name).pressSequentially('Too short');
    await button(page, 'advertiser').click();
    await expect(box(page, name)).toBeFocused();
    await expect(box(page, name)).toHaveAccessibleDescription(hintOf(name)!);
    await box(page, name).fill('A text that is long enough');
    await expect(box(page, name)).toHaveAttribute('maxlength', '1000');
  }
  expect(sent()).toEqual([]);
});

// ------------------------------------------------------------------------------------------------ the keyboard, and long names

test('all of it can be done with the keyboard', async ({ page }) => {
  const { sent } = await join(page, '/join-team');
  await choice(page, 'booster').focus();
  await page.keyboard.press('Space');
  await page.keyboard.press('ArrowRight');
  await expect(choice(page, 'advertiser')).toBeChecked();
  await expect(choice(page, 'advertiser')).toBeFocused();
  await expect(form(page)).toBeVisible();

  await page.keyboard.press('Tab');
  await expect(box(page, 'character_name')).toBeFocused();
  await page.keyboard.type('Thrall');
  await page.keyboard.press('Tab');
  await page.keyboard.type('Illidan');
  await page.keyboard.press('Tab');
  await page.keyboard.press('Space');
  await page.keyboard.press('ArrowRight');
  await expect(form(page).getByRole('radio', { name: 'US', exact: true })).toBeChecked();
  for (const text of ['Ten years of keys and raids', '10', 'English', 'Dawn', PARTS.advertiser.why_join]) {
    await page.keyboard.press('Tab');
    await page.keyboard.type(text);
  }
  await page.keyboard.press('Tab');
  await expect(button(page, 'advertiser')).toBeFocused();
  await page.keyboard.press('Enter');

  await expect(frame(page).getByRole('heading', { name: WORDS.sent })).toBeFocused();
  expect(sent()).toEqual([{
    character_name: 'Thrall', character_realm: 'Illidan', region: 'US', experience_description: 'Ten years of keys and raids', hours_per_week: 10,
    booster: null, advertiser: { ...PARTS.advertiser, languages: ['English'] },
  }]);
});

const LONG_NAME = { ...BUYER, discord_username: 'WWÑandúcórrêveïdîlêWWÁéíóúWWÇüœß' };
const IN_EACH_STATE = {
  'nothing sent': {}, 'both refused': { booster: REFUSED, advertiser: REFUSED }, 'one that waits': { booster: WAITS }, 'an advertiser': { advertiser: HAS_ROLE },
  'a booster who waits for the other': { booster: HAS_ROLE, advertiser: WAITS },
};

// One test for each state: all of them in one take longer than a test has on a slow computer
for (const [screen, size] of Object.entries(SIZES)) {
  for (const [state, states] of Object.entries(IN_EACH_STATE)) {
    test(`with long names, nothing goes over the edge on ${screen}: ${state}`, async ({ page }) => {
      await page.setViewportSize(size);
      for (const one of CHOICES) {
        await join(page, `/join-team?as=${one}`, { user: LONG_NAME, states });
        await expect(frame(page).getByText(LONG_NAME.discord_username)).toBeVisible();
        await expect(frame(page).getByRole('heading').first()).toBeVisible();
        expect(await fitsTheScreen(page), one).toBe(true);
      }
    });
  }

  test(`with long names, nothing goes over the edge on ${screen}: the form filled in`, async ({ page }) => {
    await page.setViewportSize(size);
    await join(page, '/join-team?as=both', { user: LONG_NAME });
    for (const name of ['character_name', 'experience_description', 'why_join'] as const) await box(page, name).fill('Ñandú-'.repeat(40));
    expect(await fitsTheScreen(page)).toBe(true);
  });
}
