import { test, expect, type Locator, type Page } from '@playwright/test';
import { ORDER, open, popup } from './team-page';

/** The pictures of an order, and the evidence of a dispute. An <img> and a link send no session: only the signature
 *  of their address opens them, and it ends. The API is mocked, and it answers 403 to anything else. */

const PNG = 'public/favicon-16.png';
const PICTURES = `/orders/${ORDER.id}/screenshots`;
const playing = { ...ORDER, status: 'in_progress', assembly_status: 'in_progress', current_step: 'preparing', required_boosters: 1 };
const TRACKING = {
  order_id: ORDER.id, order_number: 'WOW-7', current_step: 'preparing', step_name: 'Preparing', step_description: '',
  step_order: 2, total_steps: 7, step_updated_at: null, started_at: null, estimated_completion: null, service_name: 'Heroic Raid',
};
const picture = (id: string, caption: string, more: object = {}) => ({
  id, order_id: ORDER.id, caption, booster_name: 'Ana', created_at: '2026-12-26T10:00:00', can_delete: false, ...more,
});

/** An API with these pictures. `signature` is the one that opens a file now. */
async function show(page: Page, role: string, path: string, pictures: object[], order: object = playing, answers: object = {}) {
  const files = { signature: 'one', pictures, opened: [] as string[], uploads: [] as string[], refusal: null as [number, unknown] | null, deleted: [] as string[] };
  const link = (id: string) => `/uploads/screenshots/${id}.png?expires=1&signature=${files.signature}`;
  const mocked = await open(page, role, path, { answers: {
    '/orders/': { orders: [order], total: 1, page: 1, page_size: 20 }, [`/orders/${ORDER.id}`]: order,
    [`/orders/lookup/${ORDER.order_number}`]: order, [`/orders/${ORDER.id}/tracking`]: TRACKING,
    '/orders/rolling/active': [order], ...answers,
  }, before: async () => {
    // Nothing for the parts of a page that a case is not about: they say that they could not be read.
    await page.route((url) => (answers as Record<string, unknown>)[url.pathname] === null, (route) => route.fulfill({ status: 404, json: {} }));
    await page.route((url) => url.pathname.startsWith('/uploads/'), async (route) => {
      const { searchParams, pathname } = new URL(route.request().url());
      files.opened.push(pathname);
      expect(route.request().headers().authorization).toBeUndefined();
      await route.fulfill(searchParams.get('signature') === files.signature
        ? { path: PNG, contentType: 'image/png' } : { status: 403, json: { detail: 'This link has ended' } });
    });
    await page.route((url) => url.pathname.startsWith(PICTURES), async (route) => {
      const request = route.request();
      if (request.method() === 'POST') {
        files.uploads.push(request.postDataBuffer()!.toString('latin1'));
        if (files.refusal) return route.fulfill({ status: files.refusal[0], json: { detail: files.refusal[1] } });
        const added = picture('new', 'Just now');
        files.pictures = [...files.pictures, added];
        return route.fulfill({ json: added });
      }
      if (request.method() === 'DELETE') {
        const id = new URL(request.url()).pathname.split('/').pop()!;
        files.deleted.push(id);
        files.pictures = files.pictures.filter((one) => (one as { id: string }).id !== id);
        return route.fulfill({ json: { success: true } });
      }
      return route.fulfill({ json: files.pictures.map((one) => ({ ...one, image_url: link((one as { id: string }).id) })) });
    });
  } });
  return { ...mocked, files };
}

/** Really painted, and not only an <img> with an address. */
const painted = async (image: Locator) => {
  await expect(image).toBeVisible();
  await expect.poll(() => image.evaluate((element: HTMLImageElement) => element.complete && element.naturalWidth)).toBe(16);
};

for (const [who, role, path] of [
  ['the customer on the page of the order', 'customer', '/lookup?order=WOW-7'],
  ['an admin on the page of the order', 'admin', `/admin/orders/${ORDER.id}`],
] as const) {
  test(`a picture is painted for ${who}`, async ({ page }) => {
    const { files } = await show(page, role, path, [picture('a', 'First boss')]);

    await painted(page.getByRole('img', { name: 'First boss' }));
    await expect(page.getByText('Progress Screenshots (1)')).toBeVisible();
    await page.getByRole('button', { name: 'Open First boss' }).click();
    const large = page.getByRole('dialog', { name: 'First boss' });
    await painted(large.getByRole('img', { name: 'First boss' }));
    await expect(large.getByText('By Ana')).toBeVisible();
    await expect(large.getByRole('button', { name: 'Delete' })).toHaveCount(0);
    expect(new Set(files.opened)).toEqual(new Set(['/uploads/screenshots/a.png']));
  });
}

/** The rest of the dashboard: the cards of the loyalty tier, the milestones and the friends are not about this. */
const DASHBOARD = {
  '/customer/stats': { total_orders: 1, completed_orders: 0, average_rating_given: null, total_gold_spent: 0, member_since: null },
  '/customer/tier': null, '/customer/milestones': null, '/customer/referral': null, '/customer/loyalty-balance': null,
};

test('the customer opens them from the list of their orders', async ({ page }) => {
  await show(page, 'customer', '/dashboard', [picture('a', 'First boss')], { ...playing, screenshot_count: 1 }, DASHBOARD);

  await expect(page.getByText('First boss')).toHaveCount(0);
  await page.getByRole('button', { name: 'Screenshots (1)' }).click();

  await painted(page.getByRole('img', { name: 'First boss' }));
});

test('the list of orders follows how many there are', async ({ page }) => {
  const { files, send } = await show(page, 'customer', '/dashboard', [], { ...playing, screenshot_count: 0 }, DASHBOARD);
  await expect(page.getByRole('link', { name: 'View', exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: /Screenshots/ })).toHaveCount(0);
  const now = async (pictures: object[]) => {
    files.pictures = pictures;
    await page.route((url) => url.pathname === '/orders/', (route) => route.fulfill({
      json: { orders: [{ ...playing, screenshot_count: pictures.length }], total: 1, page: 1, page_size: 20 },
    }));
    send({ type: 'screenshots_update', data: { order_id: ORDER.id } });
  };

  await now([picture('a', 'First boss')]);
  await page.getByRole('button', { name: 'Screenshots (1)' }).click();
  await painted(page.getByRole('img', { name: 'First boss' }));
  const rows = await page.getByRole('row').count();
  await now([]);

  await expect(page.getByRole('button', { name: /Screenshots/ })).toHaveCount(0);
  await expect(page.getByRole('row')).toHaveCount(rows - 1);  // nor an empty one, that nothing would close
});

test('an order without pictures says nothing of them', async ({ page }) => {
  await show(page, 'customer', '/dashboard', [], { ...playing, screenshot_count: 0 }, DASHBOARD);

  await expect(page.getByRole('link', { name: 'View', exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: /Screenshots/ })).toHaveCount(0);
});

test('a cancelled order still shows them', async ({ page }) => {
  await show(page, 'customer', '/lookup?order=WOW-7', [picture('a', 'First boss')], { ...playing, status: 'cancelled' });

  await painted(page.getByRole('img', { name: 'First boss' }));
});

for (const [name, path] of [['My Orders', '/booster/orders'], ['the orders open for roll', '/booster/rolling']] as const) {
  test(`a picture is painted, uploaded and refused with its reason in ${name}`, async ({ page }) => {
    const { files } = await show(page, 'booster', path, [picture('a', 'First boss')]);
    await page.getByText('WOW-7', { exact: true }).first().click();
    await painted(page.getByRole('img', { name: 'First boss' }));

    const send = async () => {
      await page.locator('#screenshot-upload').setInputFiles(PNG);
      await page.getByPlaceholder('e.g. Boss kill screenshot').fill('Last boss');
      await page.getByRole('button', { name: 'Upload', exact: true }).click();
    };
    files.refusal = [400, 'Maximum 20 screenshots per order'];
    await send();
    await expect(popup(page, 'Maximum 20 screenshots per order')).toBeVisible();
    files.refusal = [422, [{ type: 'string_too_long', loc: ['body', 'caption'], msg: 'String should have at most 255 characters' }]];
    await send();  // the same file again
    await expect(popup(page, 'caption: String should have at most 255 characters')).toBeVisible();
    files.refusal = null;
    await send();

    await painted(page.getByRole('img', { name: 'Just now' }));
    await expect(page.getByText('Screenshots (2/20)')).toBeVisible();
    expect(files.uploads).toHaveLength(3);
    expect(files.uploads[2]).toMatch(/name="caption"\r\n\r\nLast boss\r\n/);
  });
}

test('a picture that is too big is not sent', async ({ page }) => {
  const { files } = await show(page, 'booster', '/booster/orders', []);
  await page.getByText('WOW-7', { exact: true }).first().click();
  await expect(page.getByText('Max 10 MB per image')).toBeVisible();

  await page.locator('#screenshot-upload').evaluate((input: HTMLInputElement) => {
    const chosen = new DataTransfer();
    chosen.items.add(new File([new Uint8Array(10 * 1024 * 1024 + 1)], 'boss.png', { type: 'image/png' }));
    input.files = chosen.files;
    input.dispatchEvent(new Event('change', { bubbles: true }));
  });

  await expect(popup(page, 'This picture is too big: 10 MB at most')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Upload', exact: true })).toHaveCount(0);
  expect(files.uploads).toEqual([]);
});

test('a new picture, and one that was deleted, are seen without loading the page again', async ({ page }) => {
  const { files, send } = await show(page, 'customer', '/lookup?order=WOW-7', [picture('a', 'First boss')]);
  await painted(page.getByRole('img', { name: 'First boss' }));

  files.pictures = [picture('a', 'First boss'), picture('b', 'Second boss')];
  send({ type: 'screenshots_update', data: { order_id: ORDER.id } });
  await painted(page.getByRole('img', { name: 'Second boss' }));

  files.pictures = [picture('b', 'Second boss')];
  send({ type: 'screenshots_update', data: { order_id: ORDER.id } });
  await expect(page.getByRole('img', { name: 'First boss' })).toHaveCount(0);
});

test('whoever loses the order stops seeing them', async ({ page }) => {
  const { send } = await show(page, 'booster', '/lookup?order=WOW-7', [picture('a', 'First boss')]);
  await painted(page.getByRole('img', { name: 'First boss' }));

  await page.route(`**${PICTURES}`, (route) => route.fulfill({ status: 403, json: { detail: 'Access denied' } }));
  send({ type: 'team_update', data: { order_id: ORDER.id } });

  await expect(page.getByRole('img', { name: 'First boss' })).toHaveCount(0);
});

test('a page left open for longer than the link gets another one', async ({ page }) => {
  const { files } = await show(page, 'customer', '/lookup?order=WOW-7', [picture('a', 'First boss')]);
  await painted(page.getByRole('img', { name: 'First boss' }));

  files.signature = 'two';  // the first one has ended, and the page does not know it
  await page.getByRole('button', { name: 'Open First boss' }).click();

  await painted(page.getByRole('dialog').getByRole('img', { name: 'First boss' }));
  await painted(page.getByRole('button', { name: 'Open First boss' }).getByRole('img'));  // it was painted: it stays
});

test('a file that is lost says so, and is not asked for without end', async ({ page }) => {
  const { files } = await show(page, 'customer', '/lookup?order=WOW-7', [picture('a', 'First boss')]);
  await painted(page.getByRole('img', { name: 'First boss' }));
  await page.route((url) => url.pathname.startsWith('/uploads/'), (route) => {
    files.opened.push('lost');
    return route.fulfill({ status: 404, json: { detail: 'File not found' } });
  });

  await page.getByRole('button', { name: 'Open First boss' }).click();
  await expect(page.getByRole('dialog', { name: 'First boss' }).getByText('This picture cannot be shown')).toBeVisible();
  await page.waitForTimeout(1500);

  expect(files.opened.filter((one) => one === 'lost').length).toBeLessThanOrEqual(2);
});

test('whoever can delete a picture does it from the large one', async ({ page }) => {
  const { files } = await show(page, 'booster', '/booster/orders', [
    picture('a', 'First boss', { can_delete: true }), picture('b', 'Second boss'),
  ]);
  await page.getByText('WOW-7', { exact: true }).first().click();
  await page.getByRole('button', { name: 'Open Second boss' }).click();
  await expect(page.getByRole('dialog').getByRole('button', { name: 'Delete' })).toHaveCount(0);
  await page.getByRole('button', { name: 'Close' }).click();

  await page.getByRole('button', { name: 'Open First boss' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Delete' }).click();
  expect(files.deleted).toEqual([]);  // one click is not enough
  await page.getByRole('dialog').getByRole('button', { name: 'Delete it for everybody?' }).click();

  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(page.getByRole('img', { name: 'First boss' })).toHaveCount(0);
  await painted(page.getByRole('img', { name: 'Second boss' }));
  expect(files.deleted).toEqual(['a']);
});

const DISPUTE = {
  id: 'dispute-1', order_id: ORDER.id, order_number: 'WOW-7', category: 'timing', subject: 'Late', description: 'Very',
  status: 'open', priority: 1, resolution_type: null, resolution_notes: null, refund_amount: null, discord_channel_id: null,
  created_at: '2026-12-26T10:00:00', updated_at: '2026-12-26T10:00:00', resolved_at: null,
};

/** Who is in it, as the API says it of one that is read alone. */
const WHO = { customer: { id: 'user-1', name: 'Eva', avatar: null }, booster: { id: 'booster-1', name: 'Ana' }, resolution: null };

/** The panel of the admins needs all of this for the rest of its page. */
const PANEL = {
  '/operations/disputes': { disputes: [{
    ...DISPUTE, customer_id: 'user-1', customer_name: 'Eva', booster_id: 'booster-1', booster_name: 'Ana', assigned_to: null,
    assigned_name: null, evidence_count: 2, message_count: 0, team: null,
  }] },
  '/operations/disputes/stats': { total: 1, open: 1, resolved: 0, resolution_rate: 0, by_category: {} },
};

/** A dispute with a picture and a PDF. `given` is the signature that the API gives, and a file opens
 *  with `files.signature`. */
async function showEvidence(page: Page, who: 'customer' | 'admin' = 'customer') {
  const { files } = who === 'admin'
    ? await show(page, 'admin', '/admin/orders/disputes', [], playing, PANEL)
    : await show(page, 'customer', '/disputes', [], playing, { '/operations/disputes/my': { disputes: [DISPUTE] } });
  const evidence = { given: 'one', files };
  const one = (id: string, kind: string, type: string) => ({
    id, file_url: `/uploads/disputes/${id}.${kind}?expires=1&signature=${evidence.given}`, file_type: type, description: null,
    uploaded_by: 'user-1', uploaded_at: '2026-12-26T10:00:00',
  });
  await page.route((url) => url.pathname === '/operations/disputes/dispute-1', (route) => route.fulfill({
    json: { ...DISPUTE, ...WHO, evidence: [one('one', 'png', 'image'), one('log', 'pdf', 'document')], messages: [] },
  }));
  return evidence;
}
const opensWith = (page: Page, signature: string) =>
  expect(page.getByRole('link', { name: 'log.pdf', exact: true }))
    .toHaveAttribute('href', `http://localhost:8000/uploads/disputes/log.pdf?expires=1&signature=${signature}`);

for (const who of ['customer', 'admin'] as const) test(`the evidence of a dispute opens with its link: ${who}`, async ({ page }) => {
  await showEvidence(page, who);
  await page.getByText('Late', { exact: true }).first().click();

  await painted(page.getByRole('img', { name: 'one.png' }));
  // On the address of the API: the one of the web has no files. And its text does not tell the signature.
  await opensWith(page, 'one');
  await expect(page.getByText('signature')).toHaveCount(0);
});

for (const who of ['customer', 'admin'] as const) test(`the evidence gets new links before the ones it has end: ${who}`, async ({ page }) => {
  await page.clock.install();
  const evidence = await showEvidence(page, who);
  await page.getByText('Late', { exact: true }).first().click();
  await opensWith(page, 'one');
  const look = (state: string) => page.evaluate((visibility) => {
    Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => visibility });
    document.dispatchEvent(new Event('visibilitychange', { bubbles: true }));
  }, state);

  await look('hidden');  // also in a tab that nobody looks at: they can come back to click on it
  evidence.given = 'two';
  await page.clock.fastForward(4 * 60 * 1000);
  await opensWith(page, 'two');

  evidence.given = 'three';  // the computer slept, and no clock ran
  await look('visible');
  await opensWith(page, 'three');
});

test('a picture of the evidence asks for a new link, and an icon says that it is lost', async ({ page }) => {
  const evidence = await showEvidence(page);
  evidence.files.signature = 'two';
  await page.route((url) => url.pathname === '/uploads/disputes/one.png', async (route) => {
    evidence.given = 'two';  // from now on: the first one had ended
    await route.fallback();
  });
  await page.getByText('Late', { exact: true }).first().click();
  await painted(page.getByRole('img', { name: 'one.png' }));

  await page.route((url) => url.pathname.startsWith('/uploads/'), (route) => route.fulfill({ status: 404, json: { detail: 'File not found' } }));
  await page.reload();
  await page.getByText('Late', { exact: true }).first().click();

  const lost = page.getByRole('img', { name: 'This picture cannot be shown' });
  await expect(lost).toBeVisible();
  await expect(page.getByText('This picture cannot be shown')).toHaveCount(0);  // it does not fit in so small a place
  const { width, height } = (await lost.boundingBox())!;
  expect(Math.max(width, height)).toBeLessThanOrEqual(32);
});

test('the admins read what each file is, also when the dispute is over, and that there is none', async ({ page }) => {
  const over = { ...PANEL['/operations/disputes'].disputes[0], status: 'resolved', resolution_type: 'no_action', resolved_at: '2026-12-27T10:00:00' };
  await show(page, 'admin', '/admin/orders/disputes', [], playing, { ...PANEL, '/operations/disputes': { disputes: [over] } });
  const files = [{
    id: 'one', file_url: '/uploads/disputes/one.png?expires=1&signature=one', file_type: 'image', description: 'The boss at 40%',
    uploaded_by: 'user-1', uploaded_at: '2026-12-26T10:00:00',
  }];
  await page.route((url) => url.pathname === '/operations/disputes/dispute-1', (route) => route.fulfill({
    json: { ...over, ...WHO, resolution: { type: 'no_action', notes: 'Fine', refund_amount: null, resolved_at: over.resolved_at }, evidence: files, messages: [] },
  }));
  await page.getByText('Late', { exact: true }).first().click();
  const panel = page.getByRole('dialog', { name: 'Late' });
  await expect(panel.getByText('Evidence (1)')).toBeVisible();
  await expect(panel.getByText('The boss at 40%')).toBeVisible();
  await expect(panel.getByRole('button', { name: /Add Evidence/ })).toHaveCount(0);

  files.length = 0;
  await page.reload();  // it is in the address, so it stays open

  await expect(panel.getByText('No evidence uploaded yet')).toBeVisible();
});

test('the panel says that the evidence could not be read, and not that there is none', async ({ page }) => {
  await show(page, 'admin', '/admin/orders/disputes', [], playing, PANEL);
  await page.route((url) => url.pathname === '/operations/disputes/dispute-1', (route) => route.fulfill({ status: 404, json: { detail: 'Gone' } }));

  await page.getByText('Late', { exact: true }).first().click();

  const panel = page.getByRole('dialog', { name: 'Late' });
  await expect(panel.getByText('The evidence could not be loaded')).toBeVisible();
  await expect(panel.getByText('No evidence uploaded yet')).toHaveCount(0);
});
