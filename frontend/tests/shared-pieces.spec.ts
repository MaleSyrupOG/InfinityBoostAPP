import { expect, test, type Locator, type Page } from '@playwright/test';
import { show } from './pieces';
import { ADMIN, manyOfEach, nothingYet, order } from './panel-lists-data';
import { BUYER, ORDER, fitsTheScreen, isOnTheScreen, open } from './shop';
import { stateOf } from '../src/utils/status';

/** The pieces that every page uses: the windows, the boxes of a form, the figures, the tables of the admins, the notices and the error screens.
 *  What each page does with them is in its own tests. The API is mocked. */

const PHONE = { width: 390, height: 844 }, LAPTOP = { width: 1366, height: 768 };
const box = async (what: Locator) => (await what.boundingBox())!;
const main = (page: Page) => page.getByRole('main');
const BOSS = { ...ADMIN, is_owner: true };
const orders = (page: Page, path = '/admin/orders', more: object = {}) => open(page, path, { user: BOSS, answers: { ...manyOfEach().answers, ...more } });

// --------------------------------------------------------------------------------------------------- the windows

const WINDOW = `
  import { useState } from 'react'
  import Modal from '~/components/ui/Modal'
  import { ConfirmAction } from '~/components/admin/shared'
  function Page() {
    const [isOpen, setIsOpen] = useState(false), [asks, setAsks] = useState(false)
    return (
      <>
        <button onClick={() => setIsOpen(true)}>Open it</button>
        <Modal isOpen={isOpen} onClose={() => setIsOpen(false)} title="A Window" footer={<button onClick={() => setAsks(true)}>Delete</button>}>
          <label>Name <input /></label>
        </Modal>
        <ConfirmAction isOpen={asks} onConfirm={() => {}} onCancel={() => setAsks(false)} title="Delete it?" message="It cannot be undone." />
      </>
    )
  }
  show(<Page />)`;

test('a window has a name, keeps the keyboard inside and gives it back', async ({ page }) => {
  await show(page, WINDOW);
  const opener = page.getByRole('button', { name: 'Open it' }), modal = page.getByRole('dialog', { name: 'A Window' });

  await opener.click();
  const close = modal.getByRole('button', { name: 'Close' });
  await expect(close).toBeFocused();
  const { width, height } = await box(close);
  expect(Math.min(width, height)).toBeGreaterThanOrEqual(44);
  expect(await page.evaluate(() => getComputedStyle(document.documentElement).overflow)).toBe('hidden');  // what is under it stays where it is

  for (const next of [modal.getByLabel('Name'), modal.getByRole('button', { name: 'Delete' }), close]) {
    await page.keyboard.press('Tab');
    await expect(next).toBeFocused();
  }
  await page.keyboard.press('Shift+Tab');
  await expect(modal.getByRole('button', { name: 'Delete' })).toBeFocused();

  await page.keyboard.press('Escape');
  await expect(modal).toHaveCount(0);
  await expect(opener).toBeFocused();
  expect(await page.evaluate(() => getComputedStyle(document.documentElement).overflow)).not.toBe('hidden');
});

test('a window hears the keyboard from the moment that it is there', async ({ page }) => {
  // As the ones that an address opens: React does not hurry to finish what no press asked for
  await show(page, `
    import { startTransition, useState } from 'react'
    import Modal from '~/components/ui/Modal'
    function Page() {
      const [isOpen, setIsOpen] = useState(false), [times, setTimes] = useState(0)
      return (
        <>
          <button onClick={() => startTransition(() => setIsOpen(true))}>Open it</button>
          <p>Closed {times} times</p>
          <Modal isOpen={isOpen} onClose={() => { setIsOpen(false); setTimes((n) => n + 1) }} title="A Window">Text</Modal>
        </>
      )
    }
    show(<Page />)`);
  await page.evaluate(() => new MutationObserver((_, watch) => {
    if (!document.querySelector('[role=dialog]')) return;
    watch.disconnect();
    document.body.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
  }).observe(document.body, { childList: true, subtree: true }));

  await page.getByRole('button', { name: 'Open it' }).click();

  await expect(page.getByText('Closed 1 times')).toBeVisible();
  await expect(page.getByRole('dialog')).toHaveCount(0);
});

test('a press outside closes a window, and Escape only the one that is over the others', async ({ page }) => {
  await show(page, WINDOW);
  const modal = page.getByRole('dialog', { name: 'A Window' }), question = page.getByRole('alertdialog', { name: 'Delete it?' });
  await page.getByRole('button', { name: 'Open it' }).click();

  await modal.getByRole('button', { name: 'Delete' }).click();
  await expect(question.getByRole('button', { name: 'Cancel' })).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(question).toHaveCount(0);
  await expect(modal.getByRole('button', { name: 'Delete' })).toBeFocused();

  await modal.getByLabel('Name').click();
  await expect(modal).toBeVisible();
  await page.mouse.click(5, 5);
  await expect(modal).toHaveCount(0);
});

test('a question that is being answered stays until the answer comes', async ({ page }) => {
  await show(page, `
    import { useState } from 'react'
    import { ConfirmAction } from '~/components/admin/shared'
    function Page() {
      const [isOpen, setIsOpen] = useState(true), [isPending, setIsPending] = useState(false)
      return <ConfirmAction isOpen={isOpen} isPending={isPending} onConfirm={() => setIsPending(true)} onCancel={() => setIsOpen(false)} title="Close it?" message="It is final." />
    }
    show(<Page />)`);
  const question = page.getByRole('alertdialog', { name: 'Close it?' });
  await question.getByRole('button', { name: 'Confirm' }).click();
  await expect(question.getByRole('button', { name: 'Cancel' })).toBeDisabled();

  await page.keyboard.press('Escape');
  await page.mouse.click(5, 5);

  await page.evaluate(() => new Promise(requestAnimationFrame));
  await expect(question).toBeVisible();  // it goes on, and closing it would say that it does not
});

for (const [piece, from] of [['Modal', "Modal from '~/components/ui/Modal'"], ['SlidePanel', "{ SlidePanel } from '~/components/admin/shared'"]]) {
  test(`a window is whole on a phone, and what does not fit in it scrolls: ${piece}`, async ({ page }) => {
    await page.setViewportSize(PHONE);
    await show(page, `
      import ${from}
      show(<${piece} isOpen onClose={() => {}} title="Mythic+ Keystone Dungeon With Every Bonus Loot Option" footer={<button>Save</button>}>
        {Array.from({ length: 60 }, (_, n) => <p key={n}>Line {n}</p>)}
      </${piece}>)`);
    const modal = page.getByRole('dialog');

    for (const name of ['Close', 'Save']) await isOnTheScreen(modal.getByRole('button', { name }));
    expect(await modal.getByRole('heading').evaluate((title) => title.scrollWidth - title.clientWidth)).toBe(0);  // the whole name
    await modal.getByText('Line 59').scrollIntoViewIfNeeded();
    await isOnTheScreen(modal.getByText('Line 59'));
    expect(await fitsTheScreen(page)).toBe(true);
  });
}

test('a panel gives the keyboard back to the row that opened it', async ({ page }) => {
  await page.setViewportSize(LAPTOP);
  await orders(page);
  const details = main(page).getByRole('row').filter({ hasText: 'WOW-0130' }).getByRole('button', { name: 'Details' });

  await details.focus();
  await page.keyboard.press('Enter');
  const panel = page.getByRole('dialog', { name: 'Order WOW-0130' });
  await expect(panel.getByRole('button', { name: 'Close panel' })).toBeFocused();
  await page.keyboard.press('Escape');

  await expect(panel).toHaveCount(0);
  await expect(details).toBeFocused();
});

// ------------------------------------------------------------------------------------------------ a box of a form

test('a box of a form is tied to its name, to its hint and to what is wrong with it', async ({ page }) => {
  await show(page, `
    import Field from '~/components/ui/Field'
    show(<>
      <Field label="Realm" required hint="As the game writes it." error="A realm is required">{(control) => <input {...control} />}</Field>
      <Field label="Notes" optional>{(control) => <textarea {...control} />}</Field>
      <Field label="Rate">{(control) => <input {...control} />}</Field>
    </>)`);
  const realm = page.getByRole('textbox', { name: 'Realm', exact: true }), notes = page.getByRole('textbox', { name: 'Notes (optional)' }), rate = page.getByRole('textbox', { name: 'Rate', exact: true });

  await page.getByText('Realm *').click();
  await expect(realm).toBeFocused();
  await expect(realm).toHaveAccessibleDescription('As the game writes it. A realm is required');
  await expect(realm).toHaveAttribute('aria-required', 'true');
  await expect(realm).toHaveAttribute('aria-invalid', 'true');
  await expect(page.getByRole('alert')).toHaveText('A realm is required');
  await expect(main(page).getByText('*', { exact: true })).toHaveCount(1);
  for (const other of [notes, rate]) {
    await expect(other).not.toHaveAttribute('aria-required');
    await expect(other).not.toHaveAttribute('aria-invalid');
    await expect(other).toHaveAccessibleDescription('');
  }
});

// ---------------------------------------------------------------------------------------------------- the figures

const FIGURES = `
  import StatCard, { StatCards } from '~/components/ui/StatCard'
  show(<StatCards>
    <StatCard label="Total Orders" value={0} />
    <StatCard label="Platform Earnings" help="What is left of the gold of every order after what boosters, advertisers and affiliates earn." />
    <StatCard label="New Orders" value={12} change={50} note="8 in the 7 days before" help="Orders created in the last 7 days." />
  </StatCards>)`;

test('a figure has its name over it, and a dash until it is known', async ({ page }) => {
  await show(page, FIGURES);
  const figure = (name: string) => main(page).locator('.bg-midnight-deep').filter({ hasText: name });

  await expect(figure('Total Orders')).toHaveText('Total Orders0');  // a zero is known
  await expect(figure('Platform Earnings')).toHaveText('Platform Earnings—');
  await expect(figure('New Orders')).toHaveText('New Orders12+50%8 in the 7 days before');
});

test('on a phone the figures go two by two, the last one takes the line, and nothing is under 12px', async ({ page }) => {
  await page.setViewportSize(PHONE);
  await show(page, FIGURES);
  const [first, second, third] = await Promise.all(['Total Orders', 'Platform Earnings', 'New Orders'].map((name) => box(main(page).locator('.bg-midnight-deep').filter({ hasText: name }))));

  expect(first.y).toBe(second.y);
  expect(third.y).toBeGreaterThan(first.y);
  expect(third.width).toBeCloseTo(second.x + second.width - first.x, 0);
  const small = await main(page).evaluate((all) => [...all.querySelectorAll('*')].filter((one) => one.textContent && parseFloat(getComputedStyle(one).fontSize) < 12).map((one) => one.textContent));
  expect(small).toEqual([]);
});

test('the help of a figure is whole on the screen, wherever its card is', async ({ page }) => {
  for (const viewport of [PHONE, LAPTOP]) {
    await page.setViewportSize(viewport);
    await show(page, FIGURES);
    for (const [name, says] of [['Platform Earnings', /^What is left of the gold/], ['New Orders', /^Orders created in the last/]] as const) {
      const button = main(page).locator('.bg-midnight-deep').filter({ hasText: name }).getByRole('button', { name: 'Help' });
      await button.click();
      await isOnTheScreen(page.getByText(says));
      await page.mouse.move(viewport.width / 2, viewport.height - 5);
      await page.mouse.down();
      await expect(page.getByText(says)).toHaveCount(0);
      await page.mouse.up();
    }
  }
});

test('the title of a page is bigger than the ones of its parts, which are headings under it', async ({ page }) => {
  const size = (what: Locator) => what.evaluate((element) => parseFloat(getComputedStyle(element).fontSize));
  await orders(page, '/admin');
  const title = main(page).getByRole('heading', { level: 1 }), part = main(page).getByRole('heading', { level: 2, name: 'Key Metrics' });

  for (const viewport of [LAPTOP, PHONE]) {
    await page.setViewportSize(viewport);
    expect(await size(title)).toBeGreaterThan(await size(part));
  }
});

// ---------------------------------------------------------------------------------------------------- small pieces

test('the button of an empty list opens its page without loading the app again', async ({ page }) => {
  await show(page, `
    import { Route, Routes } from 'react-router'
    import EmptyState from '~/components/EmptyState'
    show(<Routes>
      <Route path="/" element={<EmptyState variant="generic" title="No Orders Yet" action={{ label: 'Browse Services', href: '/services' }} />} />
      <Route path="/services" element={<p>The services</p>} />
    </Routes>)`);

  await page.getByRole('link', { name: 'Browse Services' }).click();

  await expect(page.getByText('The services')).toBeVisible();
});

test('the infinity of the brand closes on both sides', async ({ page }) => {
  await show(page, `
    import EmptyState from '~/components/EmptyState'
    import InfinityLoader from '~/components/InfinityLoader'
    show(<><EmptyState variant="generic" title="Select an Order" /><InfinityLoader /></>)`);
  const drawn = await main(page).locator('svg path').evaluateAll((paths) => paths.map((path) => {
    const line = path as SVGPathElement, long = line.getTotalLength(), { x, y, width, height } = line.getBBox(), middle = { x: x + width / 2, y: y + height / 2 };
    const at = (part: number) => { const { x, y } = line.getPointAtLength(long * part); return [x - middle.x, y - middle.y]; };
    return { ends: Math.hypot(at(0)[0] - at(1)[0], at(0)[1] - at(1)[1]), middle: Math.hypot(...at(0.5) as [number, number]), sides: at(0.25)[0] + at(0.75)[0] };
  }));

  expect(drawn).toHaveLength(3);  // the one of the box, and the two of the loader
  for (const { ends, middle, sides } of drawn) {
    expect(ends).toBeLessThan(0.1);  // it ends where it began
    expect(middle).toBeLessThan(0.5);  // and crosses itself in the middle, between two sides that are the same
    expect(Math.abs(sides)).toBeLessThan(0.5);
  }
});

test('an order that is late says it with the badge of every state, and how much of its time has passed under it', async ({ page }) => {
  await show(page, `
    import { SLABadge } from '~/components/admin/shared'
    show(<ul>
      <li><SLABadge status="warning" percentage={78.4} /></li><li><SLABadge status="critical" percentage={93} /></li>
      <li><SLABadge status="breached" percentage={1250.4} /></li><li><SLABadge status="ok" percentage={10} /></li>
    </ul>)`);
  const rows = main(page).getByRole('listitem');

  await expect(rows).toHaveText(['At Risk78% of its time', 'Almost Late93% of its time', 'Late1,250% of its time', '']);
  for (const [n, state] of ['warning', 'critical', 'breached'].entries()) {
    // Under it in every row: next to it, the longest of them broke the line and the column was not straight
    const [badge, time] = [await box(rows.nth(n).getByText(stateOf('sla', state).label, { exact: true })), await box(rows.nth(n).getByText('of its time'))];
    expect(time.y).toBeGreaterThanOrEqual(badge.y + badge.height);
    expect([time.x, time.height < 20, time.width > 60]).toEqual([badge.x, true, true]);  // everybody reads it, and in one line
    await expect(rows.nth(n).getByText(stateOf('sla', state).label, { exact: true })).toHaveClass(new RegExp(stateOf('sla', state).className.replace(/[/]/g, '.')));
  }
  for (const text of await rows.locator('span').all()) {
    expect(await text.evaluate((one) => getComputedStyle(one).animationName)).toBe('none');  // it was red and blinked
    expect(await text.evaluate((one) => parseFloat(getComputedStyle(one).fontSize))).toBeGreaterThanOrEqual(12);
  }
  await expect(main(page).getByRole('status')).toHaveCount(0);  // it is no news for a screen reader: there is one in each row of a list

  await page.setViewportSize(PHONE);  // in a card every value is at the right
  const [late, time] = [await box(rows.nth(2).getByText('Late', { exact: true })), await box(rows.nth(2).getByText('of its time'))];
  expect(late.x + late.width).toBeCloseTo(time.x + time.width, 0);
});

test('Previous and Next have room for a finger on a phone', async ({ page }) => {
  await page.setViewportSize(PHONE);
  await open(page, '/dashboard', { answers: { 'GET /orders/': { orders: [ORDER], total: 60, page: 1, page_size: 25 } } });

  for (const name of ['Previous', 'Next']) expect((await box(page.getByRole('button', { name, exact: true }))).height).toBeGreaterThanOrEqual(44);
});

test('a review says its stars with a number', async ({ page }) => {
  const review = { id: 'r-1', rating: 4, comment: 'Kind and fast', customer_name: 'Zoë', booster_name: 'Bea', service_name: 'Mythic+ 10', is_public: true, created_at: '2026-12-26T18:30:00' };
  await open(page, '/boosters/b-1', { answers: {
    '/customer/boosters/b-1': { id: 'b-1', discord_username: 'Bea', discord_avatar: null, booster_bio: null, booster_specialties: [], total_completed: 1, average_rating: 4, is_available: true },
    '/customer/boosters/b-1/reviews': { reviews: [review], total: 1, page: 1, page_size: 10 },
  } });

  await expect(page.getByRole('img', { name: '4 of 5 stars' })).toBeVisible();
});

test.describe('with a finger', () => {
  test.use({ hasTouch: true, viewport: PHONE });

  test('the help of a card opens, and not the list of the card', async ({ page }) => {
    await orders(page, '/admin');
    const card = page.locator('[data-walkthrough="command-center"]').getByRole('link').filter({ hasText: 'Pending Orders' }), help = card.getByRole('button', { name: 'Help' });
    const { x, y, width, height } = await box(help);

    await page.touchscreen.tap(x + width / 2 + 16, y + height / 2);  // a finger is not exact
    const says = page.getByText('Orders awaiting payment confirmation. Click to view and process them.');
    await expect(says).toBeVisible();
    await expect(page).toHaveURL('/admin');
    await help.tap();
    await expect(says).toHaveCount(0);
    await help.tap();
    await says.tap();
    await expect(says).toHaveCount(0);
    await expect(page).toHaveURL('/admin');

    await card.getByText('Pending Orders').tap({ position: { x: 4, y: 4 } });
    await expect(page).toHaveURL('/admin/orders?status=pending');
  });
});

// ------------------------------------------------------------------------------------------ the tables of the admins

test('a table is put in order with the keyboard, and says how it is', async ({ page }) => {
  await page.setViewportSize(LAPTOP);
  await orders(page);
  const id = page.getByRole('columnheader', { name: 'Order' }), first = main(page).locator('tbody').getByRole('row').first();
  await expect(first).toContainText('WOW-0130');
  await expect(id).toHaveAttribute('aria-sort', 'none');
  await expect(page.getByRole('columnheader', { name: 'Booster' })).not.toHaveAttribute('aria-sort');

  await id.getByRole('button').focus();
  await page.keyboard.press('Enter');
  await expect(first).toContainText('WOW-0001');
  await expect(id).toHaveAttribute('aria-sort', 'ascending');
  await page.keyboard.press('Enter');
  await expect(first).toContainText('WOW-0130');
  await expect(id).toHaveAttribute('aria-sort', 'descending');

  for (const name of ['Search', 'Rows per page']) await expect(main(page).getByLabel(name, { exact: true })).toBeVisible();
});

test('a search that finds nothing is not an empty list, and an empty list has nothing to search', async ({ page }) => {
  const controls = [main(page).getByLabel('Search', { exact: true }), main(page).getByLabel('Rows per page'), page.getByRole('button', { name: 'Export CSV' })];
  const users = { '/admin/users': [{ ...BUYER, id: 'u-1', roles: ['customer'], is_banned: false, created_at: '2026-12-26T18:30:00' }] };
  await orders(page, '/admin/people/users', users);
  await main(page).getByLabel('Search', { exact: true }).fill('nobody has this name');
  await expect(main(page).getByText('No results match your filters')).toBeVisible();
  await expect(main(page).getByText('No users')).toHaveCount(0);
  for (const one of controls) await expect(one).toBeVisible();
  await main(page).getByRole('button', { name: 'Clear Filters' }).click();
  await expect(main(page).getByLabel('Search', { exact: true })).toHaveValue('');
  await expect(main(page).getByRole('row').filter({ hasText: BUYER.discord_username })).toBeVisible();

  await page.unrouteAll();
  await orders(page, '/admin/people/users', { '/admin/users': [] });
  await expect(main(page).getByText('No users yet')).toBeVisible();
  await expect(main(page).getByRole('button', { name: 'Clear Filters' })).toHaveCount(0);
  for (const one of controls) await expect(one).toHaveCount(0);
});

test('a page tells its table that a filter is on, and the box stays while the rows come', async ({ page }) => {
  await show(page, `
    import { useState } from 'react'
    import { DataTable } from '~/components/admin/shared'
    import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
    const columns = [{ key: 'name', header: 'Name', sortable: true }]
    show(<>
      <DataTable columns={columns} data={[]} searchKeys={['name']} emptyMessage="Nobody yet" />
      <hr />
      <DataTable columns={columns} data={[]} searchKeys={['name']} emptyMessage="Nobody here" emptyDescription="Somebody will come" isFiltered />
    </>)`);
  await expect(main(page).getByText('Nobody yet')).toBeVisible();
  await expect(main(page).getByText('No results match your filters')).toHaveCount(1);
  await expect(main(page).getByText('Nobody here')).toHaveCount(0);
  // Only the one with a filter
  await expect(main(page).getByLabel('Search', { exact: true })).toHaveCount(1);
  await expect(main(page).locator('th').getByRole('button', { name: 'Name' })).toHaveCount(1);

  // The search of an API: what was written can be taken off without losing the box
  let answers: () => void = () => {};
  const waits = new Promise<void>((done) => { answers = done; });
  await page.goto('about:blank');
  const { answers: many, lists } = manyOfEach();
  await open(page, '/admin/orders?search=zzz', { user: ADMIN, answers: many });
  await expect(main(page).getByText('No results match your filters')).toBeVisible();
  await page.route((url) => url.pathname === '/orders/', async (route) => { await waits; await route.fulfill(lists.orders.answer(null, new URL(route.request().url()).searchParams)); });
  const search = main(page).getByLabel('Search', { exact: true });
  await search.fill('');
  await expect(page).toHaveURL('/admin/orders');
  await expect(search).toBeFocused();
  answers();
  await expect(main(page).getByText('of 130 results')).toBeVisible();
  await expect(search).toBeFocused();
});

for (const [path, none] of [
  ['/admin/orders?status=disputed', 'No orders yet'], ['/admin/orders?sla=late', 'No orders yet'], ['/admin/orders/disputes?status=escalated', 'No disputes yet'],
  ['/admin/people/applications?boosters=rejected', 'No booster applications yet'], ['/admin/system/audit?from=2026-12-01', 'Nothing in the log yet'],
]) {
  test(`a list with a filter says that nothing was found with it, and keeps its search: ${path}`, async ({ page }) => {
    for (const isFiltered of [true, false]) {
      await page.unrouteAll();
      await open(page, isFiltered ? path : path.split('?')[0], { user: BOSS, answers: nothingYet() });
      await expect(main(page).getByText(isFiltered ? 'No results match your filters' : none, { exact: true }), path).toBeVisible();
      await expect(main(page).getByLabel('Search', { exact: true }), path).toHaveCount(isFiltered ? 1 : 0);
      await expect(main(page).getByRole('button', { name: 'Clear Filters' }), path).toHaveCount(isFiltered ? 1 : 0);
      if (!isFiltered) continue;
      await main(page).getByRole('button', { name: 'Clear Filters' }).click();
      await expect(page, path).toHaveURL(path.split('?')[0]);
      await expect(main(page).getByText(none, { exact: true }), path).toBeVisible();
    }
  });
}

test('a list of one page says how many there are, and has nothing to press for another one', async ({ page }) => {
  await orders(page, '/admin/orders?sla=late');

  await expect(main(page).getByText('4 results', { exact: true })).toBeVisible();
  await expect(main(page).getByRole('button', { name: /page/ })).toHaveCount(0);

  await page.unrouteAll();
  await orders(page);
  await expect(main(page).getByText('Showing 1-25 of 130 results')).toBeVisible();
  await expect(main(page).getByRole('button', { name: 'Next page' })).toBeEnabled();
});

test('on a phone the order of a list has the whole line, and the size and the file go under it', async ({ page }) => {
  await page.setViewportSize(PHONE);
  await orders(page);
  const [search, by, size, file] = await Promise.all([
    main(page).getByLabel('Search', { exact: true }), main(page).getByLabel('Sort by'), main(page).getByLabel('Rows per page'), page.getByRole('button', { name: 'Export CSV' }),
  ].map(box));

  expect(by.width).toBeCloseTo(search.width, 0);
  expect(size.y).toBeGreaterThanOrEqual(by.y + by.height);
  expect(Math.abs(size.y + size.height / 2 - file.y - file.height / 2)).toBeLessThan(2);
  for (const one of [by, size, file, await box(main(page).getByRole('button', { name: 'Next page' })), await box(main(page).getByRole('button', { name: 'Details' }).first())]) expect(one.height).toBeGreaterThanOrEqual(44);
  expect(await fitsTheScreen(page)).toBe(true);
});

test('on a tablet the search has the whole line when the size and the file go under it', async ({ page }) => {
  await page.setViewportSize({ width: 768, height: 1024 });
  await orders(page);
  const [search, size, file] = await Promise.all([
    main(page).getByLabel('Search', { exact: true }), main(page).getByLabel('Rows per page'), page.getByRole('button', { name: 'Export CSV' }),
  ].map(box));

  expect(size.y).toBeGreaterThanOrEqual(search.y + search.height);
  expect(search.x + search.width).toBeCloseTo(file.x + file.width, 0);
  expect(await fitsTheScreen(page)).toBe(true);
});

test('a link of a row does its own thing, and the rest of the row opens it', async ({ page }) => {
  await page.setViewportSize(LAPTOP);
  await orders(page, '/admin/orders/disputes');
  const row = main(page).getByRole('row').filter({ hasText: 'open 1' });

  await row.getByRole('button', { name: 'Details' }).click();
  await expect(page).toHaveURL('/admin/orders/disputes?dispute=dispute-1');
  await page.getByRole('button', { name: 'Close panel' }).click();
  await row.getByText('open 1').click();
  await expect(page).toHaveURL('/admin/orders/disputes?dispute=dispute-1');
  await page.getByRole('button', { name: 'Close panel' }).click();
  await row.getByRole('link', { name: 'WOW-0001' }).click();
  await expect(page).toHaveURL(/\/admin\/orders\/0{8}-/);
});

// ---------------------------------------------------------------------------------- the notices and the error screens

test('the admins have the notices of everybody, with the reason of the API', async ({ page }) => {
  await orders(page, '/admin/orders', { 'GET /orders/': (_: unknown, asked: URLSearchParams) => (
    asked.get('page_size') === '100' ? { status: 422, json: { detail: [{ loc: ['query', 'search'], msg: 'String should have at most 100 characters' }] } }
      : { json: { orders: [order(1)], total: 1, page: 1, page_size: 25 } }) });

  await page.getByRole('button', { name: 'Export CSV' }).click();

  const notice = page.locator('[data-sonner-toast]');
  await expect(notice).toHaveCount(1);
  await expect(notice).toContainText('Failed to export the list');
  await expect(notice.locator('[data-description]')).toHaveText('search: String should have at most 100 characters');
  await expect(notice).toHaveAttribute('data-type', 'error');
  await expect(notice).toHaveAttribute('data-y-position', 'bottom');
  // What failed looks like it, and it goes away with the keyboard too: Alt and T is the way of sonner to its notices
  const [red, green, blue] = (await notice.locator('[data-icon]').evaluate((icon) => {
    const canvas = document.createElement('canvas').getContext('2d')!;
    canvas.fillStyle = getComputedStyle(icon).color;
    canvas.fillRect(0, 0, 1, 1);
    return [...canvas.getImageData(0, 0, 1, 1).data];
  }));
  expect(red).toBeGreaterThan(1.5 * Math.max(green, blue));
  await page.keyboard.press('Alt+t');
  await page.keyboard.press('Tab');
  await page.keyboard.press('Tab');
  await expect(notice.getByRole('button', { name: 'Dismiss notification' })).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(notice).toHaveCount(0);
});

for (const [size, viewport] of Object.entries({ 'a laptop': LAPTOP, 'a phone': PHONE })) {
  test(`a notice leaves free the buttons at the end of the panel that is open, on ${size}`, async ({ page }) => {
    await page.setViewportSize(viewport);
    await orders(page, '/admin/people/users', {
      '/admin/users': [{
        ...BUYER, id: 'u-1', discord_username: 'Hugo', roles: ['customer'], is_banned: false, created_at: '2026-12-26T18:30:00', total_completed: 0, average_rating: null, total_advertised_gold: 0,
        advertiser_tier: null, admin_permissions: null,
      }],
      'POST /admin/users/u-1/sign-out': () => ({ status: 409, json: { detail: 'Hugo has just signed in again on another device. Look at the list again before you sign them out.' } }),
    });
    await main(page).getByText('Hugo').click();
    const panel = page.getByRole('dialog', { name: 'Hugo' });
    await panel.getByRole('button', { name: 'Sign Out Everywhere' }).click();
    await page.getByRole('alertdialog').getByRole('button').last().click();
    await expect(page.locator('[data-sonner-toast]')).toContainText('Hugo has just signed in again');
    await page.locator('[data-sonner-toast]').evaluate((one) => Promise.all(one.getAnimations().map((each) => each.finished)));

    for (const button of (await panel.getByRole('button').all()).slice(-3)) await isOnTheScreen(button);

    const close = await box(page.getByRole('button', { name: 'Dismiss notification' })), near = viewport === PHONE ? 16 : 0;  // a finger is not exact
    await page.mouse.click(close.x + close.width / 2 + near, close.y + close.height / 2 + near);
    await expect(page.locator('[data-sonner-toast]')).toHaveCount(0);
    await expect(panel).toBeVisible();
  });
}

test('a page that breaks says it as one that could not be read', async ({ page }) => {
  await orders(page, '/admin/system/partners', { '/admin/partners': [null] });  // something that the page cannot show
  const failed = main(page).getByRole('alert');

  await expect(failed).toContainText("We couldn't load this page.", { timeout: 15_000 });
  await expect(failed.getByRole('button', { name: 'Try again' })).toBeVisible();
});

test('the app that breaks has the button of the design to load it again', async ({ page }) => {
  await page.route(/\/Raids[-.][^/]*$/, (route) => route.abort('failed'));
  await open(page, '/raids');

  const again = page.getByRole('button', { name: 'Refresh Page' });
  await expect(again).toBeVisible({ timeout: 15_000 });
  await expect(again).toHaveCSS('background-color', 'rgb(255, 209, 0)');
  await expect(page.getByText('⚠')).toHaveCount(0);
});

for (const [what, file] of [['the file of the page', /\/Raids[-.][^/]*$/], ['the first file of all', /\/(?:index-[^/]*\.js|main\.tsx)$/]] as const) {
  test(`a test waits for no page that lost ${what} with the network of the computer: it opens it again`, async ({ page }) => {
    let lost = 0;
    await page.route(file, (route) => (lost++ ? route.fallback() : route.abort('internetdisconnected')));
    await open(page, '/raids', { answers: { '/raids': [] } });

    await expect(page.getByRole('heading', { level: 1, name: 'Raid Runs' })).toBeVisible();
    expect(lost).toBeGreaterThan(1);
  });
}

test('nothing slides for who asks their device for less movement', async ({ page }) => {
  // Where the parts of Home are as one goes down: a part that slides is in many places before it is in its own
  const places = async () => {
    await open(page, '/', { user: null });
    await expect(page.getByRole('heading', { level: 1 }).first()).toBeVisible();
    return page.evaluate(async () => {
      const parts = [...document.querySelectorAll<HTMLElement>('main [style*="translateY(30px)"]')], seen = new Set<string>();
      for (const part of parts) {
        part.scrollIntoView();
        for (let frame = 0; frame < 20; frame++) {
          await new Promise(requestAnimationFrame);
          seen.add(part.style.transform);
        }
      }
      return { parts: parts.length, seen: [...seen] };
    });
  };

  expect((await places()).seen.length).toBeGreaterThan(3);
  await page.emulateMedia({ reducedMotion: 'reduce' });
  expect(await places()).toEqual({ parts: 0, seen: [] });  // each part is in its own place from the start
});

test('on its first day no list of the admins has a control', async ({ page }) => {
  await open(page, '/admin/orders', { user: ADMIN, answers: nothingYet() });

  await expect(main(page).getByText('No orders yet')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Export CSV' })).toHaveCount(0);
});
