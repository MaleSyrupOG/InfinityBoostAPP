import { expect, test, type Page } from '@playwright/test';

// The run of docs/superpowers/specs/2026-12-27-runs-de-raid-design.md, with the third column of its example: six of the eight bosses die, the item
// drops, and the twenty boosters finish it. An admin, the leader, a booster and a customer do their part in their pages, and the other
// twenty-four do theirs through the API. The other side, with Discord, is check_whole_run in local/bot_check.py.

// What each one plays, by their profile (local/crowd.py has the same people)
const BOOSTERS: Record<string, [character: string, character_class: string, spec: string]> = {
  booster: ['Cruzada', 'paladin', 'protection'], booster2: ['Osogarra', 'druid', 'guardian'], booster3: ['Salvadora', 'priest', 'holy'],
  booster4: ['Mareaclara', 'shaman', 'restoration'], booster5: ['Nieblaserena', 'monk', 'mistweaver'], booster6: ['Escamabronce', 'evoker', 'preservation'],
  booster7: ['Dagadoble', 'rogue', 'outlaw'], booster8: ['Furiaroja', 'warrior', 'fury'], booster9: ['Hojahelada', 'death_knight', 'frost'],
  booster10: ['Ojovil', 'demon_hunter', 'havoc'], booster11: ['Justiciera', 'paladin', 'retribution'], booster12: ['Rayoférreo', 'shaman', 'enhancement'],
  booster13: ['Áccéntúatíon', 'mage', 'fire'], booster14: ['Escarcháda', 'mage', 'frost'], booster15: ['Llamavíl', 'warlock', 'destruction'],
  booster16: ['Flechazo', 'hunter', 'marksmanship'], booster17: ['Sombrávida', 'priest', 'shadow'], booster18: ['Plumalunar', 'druid', 'balance'],
  booster19: ['Alasdébrasa', 'evoker', 'devastation'], booster20: ['Truenovivo', 'shaman', 'elemental'],
};
const CUSTOMERS: Record<string, [character: string, seat: string, item?: string]> = {
  customer: ['Compra', 'VIP'], customer2: ['Ñandúcórreve', 'VIP'], customer3: ['Rosalía', 'Shared loot', 'Trinket of the last boss'],
  customer4: ['Tormentasáez', 'Shared loot'], customer5: ['Tèrésia', 'Shared loot'], customer6: ['Ülísses', 'Shared loot'],
  customer7: ['Verânica', 'Shared loot'], customer8: ['Wándawild', 'Shared loot'],
};
const EACH = 117_321, LEADS = 240_821;
const gold = (amount: number) => `${amount.toLocaleString('en-US')}g`;

test('a raid run with eight customers and twenty boosters, from the calendar to the last payout', { tag: '@raid' }, async ({ browser, baseURL }, testInfo) => {
  test.skip(!testInfo.project.metadata.disposableDemo, 'Needs a fresh disposable local stack');
  test.setTimeout(240_000);
  expect(baseURL).toBe('http://127.0.0.1:13000');

  // The API takes a few orders and payments a minute from each address. Each one here has theirs, and says it as the tunnel of Cloudflare does: the
  // gateway writes the one of this computer in X-Forwarded-For for all of them
  let addresses = 0;
  const address = () => `203.0.113.${(addresses += 1)}`;

  async function open(from?: string) {
    const page = await browser.newPage({
      baseURL, serviceWorkers: 'block', locale: 'en-US', timezoneId: 'Europe/Madrid', extraHTTPHeaders: from ? { 'CF-Connecting-IP': from } : undefined,
    });
    await page.route('**/*', (route) => (new URL(route.request().url()).origin === baseURL ? route.continue() : route.abort()));
    await page.goto('/api/local/profiles');
    return page;
  }

  const everybody = await open(); // each request of this one says whose it is
  const tokens: Record<string, string> = {};
  const whereFrom: Record<string, string> = {};
  /** What somebody asks the API. */
  async function as(key: string, method: string, path: string, body?: object) {
    whereFrom[key] ??= address();
    const ask = (headers: Record<string, string>) => everybody.evaluate(async ({ method, path, body, headers }) => {
      const answer = await fetch('/api' + path, { method, headers: { 'Content-Type': 'application/json', ...headers }, body: body && JSON.stringify(body) });
      return { status: answer.status, data: await answer.json() };
    }, { method, path, body, headers: { 'CF-Connecting-IP': whereFrom[key], ...headers } });
    tokens[key] ??= (await everybody.evaluate(async (key) => (await fetch('/api/local/session/' + key, { method: 'POST', headers: { 'X-Local-Demo': '1' } })).json(), key)).access_token;
    const { status, data } = await ask({ Authorization: 'Bearer ' + tokens[key] });
    expect(status, `${key}: ${method} ${path} ${JSON.stringify(data)}`).toBe(200);
    return data;
  }
  /** Somebody with a page of their own. */
  async function profile(key: string) {
    const page = await open(address());
    await page.evaluate(async (key) => {
      const session = await (await fetch('/api/local/session/' + key, { method: 'POST', headers: { 'X-Local-Demo': '1' } })).json();
      localStorage.setItem('token', session.access_token);
      localStorage.setItem('refresh_token', session.refresh_token);
    }, key);
    return page;
  }
  const region = (page: Page, name: string) => page.getByRole('region', { name, exact: true });
  const inMinutes = (minutes: number) => { // on the clock of the page of the admin
    const parts = Object.fromEntries(new Intl.DateTimeFormat('en-CA', {
      timeZone: 'Europe/Madrid', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
    }).formatToParts(Date.now() + minutes * 60_000).map(({ type, value }) => [type, value]));
    return `${parts.year}-${parts.month}-${parts.day}T${parts.hour}:${parts.minute}`;
  };

  // An admin schedules it, near enough to start it in this test
  const admin = await profile('admin');
  await admin.goto('/admin/raids');
  await admin.getByRole('button', { name: '+ Schedule Run' }).click();
  await admin.getByLabel('Starts', { exact: true }).fill(inMinutes(50));
  await admin.getByLabel('Cancel for the gold until, hours before').fill('0.5');
  await admin.getByLabel('The sales close, hours before').fill('0.25');
  await admin.getByLabel('Seats', { exact: true }).fill('8');
  await admin.getByLabel('Boosters', { exact: true }).fill('20');
  for (const [role, places] of [['Tank', 2], ['Healer', 4], ['Melee DPS', 6], ['Ranged DPS', 8]] as const) {
    for (let place = 0; place < places; place += 1) await admin.getByRole('button', { name: `Add ${role}` }).click();
  }
  for (const line of ['VIP', 'Shared loot', 'Trinket of the last boss']) await admin.getByRole('group', { name: line }).getByRole('checkbox').check();
  await admin.getByRole('group', { name: 'VIP' }).getByLabel('Maximum').fill('2');
  await admin.getByLabel('Who leads it').selectOption({ label: 'Local Booster' });
  await admin.getByLabel('Class', { exact: true }).selectOption('paladin');
  await admin.getByLabel('Specialization').selectOption('protection');
  const scheduled = admin.waitForResponse((answer) => answer.url().endsWith('/api/admin/raids') && answer.request().method() === 'POST');
  await admin.getByRole('button', { name: 'Schedule run', exact: true }).click();
  const run = await (await scheduled).json();
  const path = `/booster/raids/${run.number}`;

  // The leader writes their character, which the admin did not know. The others sign up, one of them in their page
  const leader = await profile('booster');
  await leader.goto(path);
  await region(leader, 'You').getByRole('button', { name: 'Add your character' }).click();
  await leader.getByLabel('Character', { exact: true }).fill(BOOSTERS.booster[0]);
  await leader.getByLabel('Realm').fill('Draenor');
  await leader.getByLabel('Faction').selectOption('alliance');
  await leader.getByRole('button', { name: 'Save changes' }).click();
  await expect(region(leader, 'You')).toContainText('Protection Paladin · Cruzada-Draenor');
  const adela = await profile('booster5');
  await adela.goto(path);
  await adela.getByRole('button', { name: 'Sign up' }).click();
  await adela.getByLabel('Class', { exact: true }).selectOption('monk');
  await adela.getByLabel('Specialization').selectOption('mistweaver');
  await adela.getByLabel('Character', { exact: true }).fill(BOOSTERS.booster5[0]);
  await adela.getByLabel('Realm').fill('Argent Dawn');
  await adela.getByLabel('Faction').selectOption('alliance');
  await adela.getByRole('button', { name: 'Sign up' }).click();
  await expect(region(adela, 'You')).toContainText('You wait for an answer.');
  for (const [key, [character_name, character_class, spec]] of Object.entries(BOOSTERS)) {
    if (['booster', 'booster5'].includes(key)) continue;
    await as(key, 'PUT', `${path}/signup`, { character_name, character_realm: 'Draenor', character_class, spec, faction: 'alliance' });
  }

  // They are in the page of the leader without loading it again, and the leader takes all of them
  const waiting = region(leader, 'Waiting').getByRole('listitem');
  await expect(waiting).toHaveCount(19, { timeout: 15_000 });
  for (let left = 18; left >= 0; left -= 1) {
    await waiting.first().getByRole('button', { name: 'Accept', exact: true }).click();
    await expect(waiting).toHaveCount(left);
  }
  await expect(region(leader, 'Boosters')).toContainText('20 of 20');
  await expect(region(leader, 'Boosters')).toContainText('8 of 8');
  await expect(region(adela, 'You')).toContainText('You have a spot.', { timeout: 15_000 });

  // A customer buys in the page of the run, and reads how to pay in the one of the order
  const customer = await profile('customer');
  await customer.goto(`/raids/${run.number}`);
  await customer.getByRole('button', { name: 'Buy a seat' }).click();
  const form = customer.getByRole('form', { name: 'Buy a seat' });
  await form.getByRole('radio', { name: /^VIP/ }).check();
  await form.getByLabel('Character', { exact: true }).fill('Compra');
  await form.getByLabel('Realm').fill('Draenor');
  await form.getByLabel('Class', { exact: true }).selectOption('paladin');
  await form.getByLabel('Faction').selectOption('horde');
  await expect(form.getByRole('status')).toContainText('Its leader plays Alliance and you Horde');  // before they pay, and in their order
  await form.getByRole('button', { name: 'Order for 1,200,000g' }).click();
  await expect(customer).toHaveURL(/\/lookup\?order=WOW-/);
  const seat = region(customer, 'Your seat');
  await expect(seat).toContainText('It is not yours until its payment is confirmed.');
  await expect(seat).toContainText('they put the raid in the Group Finder and you apply to it');
  await customer.getByRole('button', { name: 'I Sent the Gold' }).click();
  await customer.getByRole('button', { name: 'Yes, I Sent It' }).click();
  await expect(seat).toContainText('The seat is yours when an admin confirms your payment.');

  const sells = Object.fromEntries((await as('customer', 'GET', `/raids/${run.number}`)).sells.map((line: { name: string }) => [line.name, line]));
  const orders: Record<string, { id: string; order_number: string; price: number; total_gold: number; verification_code: string }> = {};
  const mine = (await as('customer', 'GET', `/raids/${run.number}/seat`)).seat;
  orders.customer = { ...(await as('admin', 'GET', `/orders/${mine.order_id}`)), price: 1_200_000 };
  for (const [key, [character_name, type, item]] of Object.entries(CUSTOMERS)) {
    if (key === 'customer') continue;
    const price = sells[type].price + (item ? sells[item].price : 0);
    const order = await as(key, 'POST', `/raids/${run.number}/seat`, {
      price_id: sells[type].id, item_id: item ? sells[item].id : null, character_name, character_realm: 'Draenor', character_class: 'mage', faction: 'horde',
      expected_price: price, expected_to_pay: price,
    });
    await as(key, 'POST', `/orders/${order.id}/submit-payment`);
    orders[key] = { ...order, price };
  }
  expect(Object.values(orders).reduce((sum, { price }) => sum + price, 0)).toBe(5_000_000);

  // An admin finds the eight payments in the page of the run, and confirms one there and the others through the API
  await admin.goto(`/admin/raids/${run.number}`);
  const payments = region(admin, 'Seats and payments');
  await expect(payments.getByText('They say that they paid: check it')).toHaveCount(8);
  await payments.getByRole('link', { name: orders.customer.order_number }).click();
  await admin.getByRole('button', { name: 'Confirm Payment' }).first().click();
  await admin.getByLabel('Code that came with the gold').fill(orders.customer.verification_code);
  await admin.getByRole('alertdialog').getByRole('button', { name: 'Confirm Payment' }).click();
  await expect(seat).toContainText('Your seat is reserved.', { timeout: 15_000 });
  for (const [key, { id, verification_code, total_gold }] of Object.entries(orders)) {
    if (key !== 'customer') await as('admin', 'POST', `/admin/orders/${id}/confirm-payment`, { payment_code: verification_code, left: total_gold });
  }
  const anybody = await open(address());
  await anybody.goto(`/raids/${run.number}`);
  await expect(anybody.getByRole('button', { name: 'Full' })).toBeDisabled();
  await expect(region(leader, 'Customers').getByRole('listitem')).toHaveCount(8, { timeout: 15_000 });
  await expect(region(leader, 'Customers').getByText('Plays Horde and the leader Alliance')).toHaveCount(8);

  // The night: everybody came. The leader starts it and says how it went, and each one reads their line
  await leader.getByRole('button', { name: 'Start the run' }).click();
  await expect(seat).toContainText('It has started.', { timeout: 15_000 });
  const report = leader.getByRole('form', { name: 'How it went' });
  await expect(report.getByRole('checkbox', { name: /finished it$/ })).toHaveCount(20);
  await report.getByLabel('Bosses that died').fill('6');
  await report.getByLabel('Bosses of the raid').fill('8');
  await report.getByLabel('Trinket of the last boss, of Rosalía-Draenor').selectOption('given');
  await report.getByRole('button', { name: 'Send the report' }).click();
  await expect(region(leader, 'How it went')).toContainText('6 of 8 bosses died');
  await expect(seat).toContainText('By the report of its leader, 6 of 8 bosses died. An admin looks at it and closes the run.', { timeout: 15_000 });
  await expect(region(adela, 'You')).toContainText('You finished it, by the report of its leader.', { timeout: 15_000 });

  // An admin reads what goes back and what each one earns, to the last coin, and closes it
  await admin.goto(`/admin/raids/${run.number}`);
  const closing = region(admin, 'Close the run');
  await expect(closing.getByLabel('Goes back')).toHaveCount(8);
  await expect(closing.getByRole('listitem', { name: 'Compra-Draenor' }).getByLabel('Goes back')).toHaveValue('300000');
  await expect(closing.getByRole('listitem', { name: 'Rosalía-Draenor' }).getByLabel('Goes back')).toHaveValue('100000');
  await expect(closing.getByRole('listitem', { name: 'Local Booster', exact: true })).toContainText(gold(LEADS));
  await expect(closing.getByText(gold(EACH), { exact: true })).toHaveCount(19);
  await expect(closing).toContainText('1,200,000g goes back and 3,800,000g stays. The part of the boosters is 2,470,000g of it.');
  await closing.getByRole('button', { name: 'Close the run' }).click();
  await admin.getByRole('alertdialog').getByRole('button', { name: 'Close the run' }).click();
  await expect(seat).toContainText('This run is over: 6 of 8 bosses died. 300,000g goes back to you.', { timeout: 20_000 });

  // The gold goes back with its receipt: one in the pages of the two, and the others through the API
  await admin.goto(`/admin/orders/${orders.customer.id}`);
  const back = region(admin, 'Order refund');
  await back.getByRole('checkbox').check();
  await back.getByRole('button', { name: 'Generate refund code' }).click();
  const receipt = (await back.locator('code').textContent())!;
  await customer.reload();
  const received = region(customer, 'Order refund');
  await received.getByLabel('Refund code').fill(receipt);
  await received.getByRole('checkbox').check();
  await received.getByRole('button', { name: 'Confirm refund' }).click();
  await expect(received).toContainText('Receipt confirmed');
  for (const [key, { id }] of Object.entries(orders)) {
    if (key === 'customer') continue;
    whereFrom.admin = address();
    const { code } = await as('admin', 'POST', `/orders/${id}/refund/send`, { amount: key === 'customer2' ? 300_000 : 100_000 });
    await as(key, 'POST', `/orders/${id}/refund/confirm`, { code });
  }

  // Booster Payouts has one line for each of the twenty. The addon mails the gold of the ones who have a character, and the others are paid by hand
  await admin.goto('/admin/payments/booster');
  await expect(admin.getByText(`${run.name} (8 seats)`, { exact: true }).first()).toBeVisible();
  await admin.getByRole('checkbox', { name: 'Select All' }).check();
  await admin.getByRole('button', { name: 'Initiate Selected (20)' }).click();
  const opened = region(admin, 'Initiation Results');
  await opened.getByRole('button', { name: 'Copy for the Addon' }).click();
  const list = region(admin, 'Gold list for the addon');
  await expect(list).toContainText(`16 mails, ${gold(16 * EACH)}`);
  await expect(list).toContainText('Bancodeboris-Draenor'); // Boris is paid in another character
  await expect(list).toContainText('Local Booster 240,821g: They have no character. They need /link-character in Discord');
  // What the addon of the game answers once it has sent all of them
  const read = atob((await list.getByLabel('Code for the addon').inputValue()).slice('[IBGold:1]'.length));
  const said = JSON.parse(new TextDecoder().decode(Uint8Array.from(read, (letter) => letter.charCodeAt(0))));
  const code = '[IBSent:1]' + btoa(JSON.stringify({
    list: said.list, character: 'Localbank-Draenor', sent: said.rows.map((row: { id: string; gold: number }) => ({ id: row.id, gold: row.gold, at: Math.floor(Date.now() / 1000) })),
  }));
  await opened.getByRole('button', { name: 'Paste the Code of the Addon' }).click();
  await opened.getByLabel('Code that the addon gave you').fill(code);
  await opened.getByRole('button', { name: 'Save It' }).click();
  await expect(opened.getByRole('status')).toContainText('16 written down.');
  const active = (await as('admin', 'GET', '/booster-payments/queue')).active_payments as { id: string; booster_name: string; status: string; amount: number }[];
  expect(active.map((one) => one.amount).sort()).toEqual([...Array(19).fill(EACH), LEADS].sort());
  const names = Object.fromEntries((await as('admin', 'GET', `${path}/crew`)).table.map((row: { character_name: string; name: string }) => [row.character_name, row.name]));
  whereFrom.admin = address();
  for (const payment of active) {
    if (payment.status === 'pending') await as('admin', 'POST', `/booster-payments/${payment.id}/mark-sent`);
  }

  // Each one confirms theirs with its code, Adela in her page. Then nobody is owed anything
  for (const [key, [character]] of Object.entries(BOOSTERS)) {
    const { id } = active.find((payment) => payment.booster_name === names[character])!;
    const { payment_code } = await as('admin', 'GET', `/booster-payments/${id}/code`);
    if (key !== 'booster5') {
      await as(key, 'POST', '/booster-payments/confirm', { payment_code });
      continue;
    }
    await adela.goto('/booster/earnings');
    await adela.getByPlaceholder(/^e\.g\., PAY-/).fill(payment_code);
    await adela.getByRole('button', { name: 'Confirm', exact: true }).click();
    await expect(adela.getByText(gold(EACH), { exact: true }).first()).toBeVisible();
  }
  const { queue, active_payments } = await as('admin', 'GET', '/booster-payments/queue');
  expect({ queue, active_payments }).toEqual({ queue: [], active_payments: [] });
  await admin.reload();
  await expect(admin.getByText('No completed orders ready for a new payout.')).toBeVisible();

  // Every coin is in the ledger. What is left is of the platform: 1,330,080
  const ledger: Record<string, number> = {};
  for (const { order_number } of Object.values(orders)) {
    for (const { type, gold_amount } of await as('admin', 'GET', `/transactions/order/${order_number}`)) ledger[type] = (ledger[type] ?? 0) + gold_amount;
  }
  expect(ledger).toEqual({ payment: 5_000_000, refund: 1_200_000, payout: 19 * EACH + LEADS });
  expect(ledger.payment - ledger.refund - ledger.payout).toBe(1_330_080);
});
