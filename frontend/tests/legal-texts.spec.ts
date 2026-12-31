import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test, type Page } from '@playwright/test';

/** The legal pages say the same as their copies in legal/, and the Privacy Policy says what the app does: what the browser keeps, and for
 *  how long. The rest of it was read against the code by hand. The API is mocked. */

const read = (path: string) => readFileSync(path, 'utf8');
const COPIES = { '/privacy': 'PrivacyPolicy', '/terms': 'TOS', '/legal': 'Legal' };
/** Titles of the pages that the copies do not write. */
const ONLY_IN_THE_PAGE = ['Website Information', 'Legal Framework', 'Service Disclaimer', 'Contact'];

async function open(page: Page, path: string) {
  await page.routeWebSocket('**/ws/orders', () => {});
  await page.route((url) => url.origin === 'http://localhost:8000', (route) => route.fulfill({ status: 404, json: { detail: 'Not mocked' } }));
  await page.goto(path);
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
}

/** The words, by parts that start with a number. A list of the page is lines with a dash in its copy, and only the copy writes the ®. */
const words = (text: string) => text.replace(/WoW®/g, 'World of Warcraft').toLowerCase().split(/[^\p{L}\p{N}]+/u).join(' ').trim().split(/ (?=\d)/);

for (const [path, name] of Object.entries(COPIES)) {
  test(`${path} and its copy say the same`, async ({ page }) => {
    await open(page, path);
    const [, updated, ...copy] = read(`../legal/InfinityBoost_${name}_EN.txt`).split('\n');
    const said = await page.locator('main section').evaluateAll((sections, untold) => sections.flatMap((section) => {
      const title = section.querySelector('h2')!.textContent!;
      return [...(untold.includes(title) ? [] : [title]), ...[...section.querySelectorAll('p, li')].map((one) => one.textContent!)];
    }), ONLY_IN_THE_PAGE);

    await expect(page.getByText(updated, { exact: true })).toBeVisible();
    expect(words(said.join('\n'))).toEqual(words(copy.join('\n')));
  });
}

test('the Privacy Policy says who has the data, and nothing that the app does not do', async ({ page }) => {
  await open(page, '/privacy');
  const policy = page.getByRole('main');

  await expect(policy).toContainText('Discord is the only way to sign in, and it does not give us your email address.');
  await expect(policy.getByRole('heading', { name: '6. Who Sees Your Data' })).toBeVisible();
  // Nobody signs up with an email, others do see a part of it, there are no cookies, and an account that is not used stays
  await expect(policy).not.toContainText(/account registration|does not sell or share|essential cookies|while the account is active/);
  // The boosters have no shifts any more, each order saves the browser too, and the bot deletes a quiet ticket and the channel of a raid run
  await expect(policy).not.toContainText(/shifts|send you notices, if you turn them on|delete nothing because of its age/);
  // A booster reads who the customer is once they take the order, and not before
  await expect(policy).toContainText('Our boosters see the orders that wait for one, with your character and your notes. The ones who do your order, and the advertiser who booked it, see your Discord name and picture and its pictures too.');
  await expect(policy).toContainText('If you buy a seat in a raid run, the others who go in it see your character and your seat, in the Discord channel of the run.');
});

test('the logs of the server have what the Privacy Policy says', async ({ page }) => {
  await open(page, '/privacy');
  await expect(page.locator('#data-collected')).toContainText('We take out names, Discord IDs, IP and email addresses, and what was searched.');

  // The API and the bot take them out (backend/tests/test_log_privacy.py). What serves the pages would write the address of each one, with what was searched
  for (const image of ['Dockerfile', '../whitelabel/templates/Dockerfile.frontend']) {
    expect(read(image).split('\n').find((line) => line.startsWith('CMD')), image).toContain('"--no-request-logging"');
  }
});

test('the Privacy Policy keeps each thing as long as the code does', async ({ page }) => {
  await open(page, '/privacy');
  const [, idle] = read('src/context/AuthContext.tsx').match(/IDLE_LIMIT_MS = (\d+) \* 60 \* 1000/)!;
  const [, session] = read('../backend/app/config.py').match(/refresh_token_expire_days: int = (\d+)/)!;
  const [, longest] = read('../backend/app/config.py').match(/session_max_days: int = Field\(default=(\d+)/)!;
  const [, code] = read('src/hooks/useReferral.ts').match(/REFERRAL_EXPIRY_DAYS = (\d+)/)!;
  const [, monitoring] = read('../docker-compose.yml').match(/--storage\.tsdb\.retention\.time=(\d+)d/)!;
  const [, copies] = read('../scripts/backup.sh').match(/BACKUP_DAYS:-(\d+)/)!;
  const [, quiet] = read('../bot/config.py').match(/TICKET_INACTIVE_HOURS", "(\d+)"/)!;
  const [, channel] = read('../backend/app/services/raid_crew.py').match(/CHANNEL_STAYS = timedelta\(hours=(\d+)\)/)!;

  const cookies = page.locator('#cookies'), retention = page.locator('#retention');
  await expect(cookies).toContainText(`when you leave the page open for ${idle} minutes without using it, after ${session} days without coming back, and always ${longest} days after you signed in`);
  await expect(retention).toContainText(`We keep copies of our data for about ${copies} days`);
  await expect(retention).toContainText(`closes by itself after ${quiet} hours without a message, and the channel of a raid run is deleted a day after it ends`);
  expect(channel).toBe('24');
  await expect(cookies).toContainText(`the code of the link that brought you, for ${code} days`);
  await expect(page.locator('#retention')).toContainText(`The monitoring of the server keeps for ${monitoring} days how many times`);
});

test('the browser keeps what the Privacy Policy says, and no cookies', async ({ page }) => {
  await open(page, '/privacy');
  // Each file of the web that keeps something, and how the policy calls it. A new one goes in both
  const KEPT = {
    'context/AuthContext.tsx': 'your sign-in', 'services/api/client.ts': 'your sign-in', 'utils/security.ts': 'your sign-in',
    'hooks/useReferral.ts': 'the code of the link that brought you', 'hooks/useRegion.ts': 'your region',
    'hooks/useOrderId.ts': 'a number that stops an order from being made twice',
    'components/HiringBanner.tsx': 'the notices that you closed', 'components/InstallPrompt.tsx': 'the notices that you closed',
    'components/NotificationPrompt.tsx': 'the notices that you closed', 'sw.js': 'the files of the website, to open it faster',
    'pages/CustomOrderForm.tsx': 'what you wrote in a custom order until you sign in',
  };
  const sources = (folder: string, kind: RegExp) => readdirSync(folder, { recursive: true, encoding: 'utf8' })
    .filter((file) => kind.test(file)).map((file) => ({ file: file.replace(/\\/g, '/'), text: read(join(folder, file)) }));
  const web = sources('src', /\.(tsx?|js)$/);

  expect(web.filter(({ text }) => /(local|session)Storage\.setItem|indexedDB|caches\.open|precacheAndRoute\(/.test(text)).map(({ file }) => file).sort())
    .toEqual(Object.keys(KEPT).sort());
  for (const called of Object.values(KEPT)) await expect(page.locator('#cookies')).toContainText(called);

  await expect(page.locator('#cookies')).toContainText('This website uses no cookies.');
  expect(web.filter(({ text }) => text.includes('document.cookie')).map(({ file }) => file)).toEqual([]);
  expect(sources('../backend/app', /\.py$/).filter(({ text }) => /\.set_cookie\(/.test(text)).map(({ file }) => file)).toEqual([]);
});

test('the terms say what the commission of an affiliate is, and nothing of paying it', async ({ page }) => {
  await open(page, '/terms');

  const [reward, commission, ...more] = await page.locator('#rewards p').allTextContents();
  expect(more).toEqual([]);
  expect(reward).toContain('It pays your next orders, and once given it is not taken back.');
  expect(commission).toBe('The commission of an affiliate is different: it is balance for their own orders, and it is taken back if its order is cancelled or undone.');
});

test('no legal text says that Infinity Boost receives gold or gives it back', async ({ page }) => {
  for (const path of Object.keys(COPIES)) {
    await open(page, path);
    const text = await page.getByRole('main').innerText();
    expect(text, path).not.toMatch(/Infinity Boost (received|receives|gets|pays|gives|answers)|gold (is|was) paid to|(gets?|goes|gives?) (it )?back (all )?(the )?(gold|to the customer)|refund/i);
  }
  await open(page, '/terms');
  await expect(page.locator('#risk-of-fraud')).toContainText('Before you give gold to anybody, check that their character is the one that the page of your order shows. Infinity Boost puts players in contact, and is not responsible for what is agreed or given outside its pages.');
});

for (const width of [390, 768, 1366]) {
  test(`the Privacy Policy fits at ${width} px, and its contents take there`, async ({ page }) => {
    await page.setViewportSize({ width, height: 800 });
    await open(page, '/privacy');
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);

    if (width < 1024) await page.getByRole('button', { name: 'Toggle table of contents' }).click();
    await page.getByRole('button', { name: '6. Who Sees Your Data' }).filter({ visible: true }).click();
    await expect(page.getByRole('heading', { name: '6. Who Sees Your Data' })).toBeInViewport();
  });
}
