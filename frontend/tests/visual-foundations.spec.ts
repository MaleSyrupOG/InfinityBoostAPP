/// <reference path="./node.d.ts" />
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { test, expect, type Page } from '@playwright/test';

async function styleOf(page: Page, tag: string, className: string, property: string, attributes: Record<string, string> = {}) {
  return page.evaluate(([tag, className, property, attributes]) => {
    const element = document.createElement(tag);
    element.className = className;
    for (const [name, value] of Object.entries(attributes)) element.setAttribute(name, value);
    if (tag === 'button') element.textContent = 'Save';
    document.body.append(element);
    const value = getComputedStyle(element).getPropertyValue(property);
    element.remove();
    return value;
  }, [tag, className, property, attributes] as const);
}

test.describe('Visual foundations', () => {
  test.beforeEach(async ({ page }) => { await page.goto('/terms'); });

  test('utilities override the shared classes', async ({ page }) => {
    expect(await styleOf(page, 'input', 'input pl-9', 'padding-left')).toBe('36px');
    expect(await styleOf(page, 'button', 'btn-primary px-4', 'padding-left')).toBe('16px');
  });

  test('shared classes keep their defaults', async ({ page }) => {
    expect(await styleOf(page, 'input', 'input', 'padding-left')).toBe('16px');
    expect(await styleOf(page, 'button', 'btn-primary', 'padding-left')).toBe('20px');
  });

  test('what the browser draws is for a dark page, and its ticks are gold', async ({ page }) => {
    for (const type of ['date', 'number', 'checkbox', 'radio']) expect(await styleOf(page, 'input', '', 'color-scheme', { type }), type).toBe('dark');
    for (const type of ['checkbox', 'radio']) expect(await styleOf(page, 'input', '', 'accent-color', { type }), type).toBe('rgb(255, 209, 0)');
  });

  test('a button has room for a finger on a phone, and one that cannot be pressed looks like it', async ({ page }) => {
    const buttons = ['btn-primary', 'btn-secondary', 'btn-danger'];
    for (const button of buttons) {
      expect(parseFloat(await styleOf(page, 'button', `${button} text-sm py-1`, 'height')), button).toBeLessThan(44);
      expect(await styleOf(page, 'button', button, 'opacity'), button).toBe('1');
      expect(parseFloat(await styleOf(page, 'button', button, 'opacity', { disabled: '' })), button).toBeLessThan(0.6);
      expect(await styleOf(page, 'button', button, 'cursor', { disabled: '' }), button).toBe('not-allowed');
    }

    await page.setViewportSize({ width: 390, height: 844 });
    for (const button of buttons) {
      expect(parseFloat(await styleOf(page, 'button', `${button} text-sm py-1`, 'height')), button).toBeGreaterThanOrEqual(44);
      expect(parseFloat(await styleOf(page, 'a', `${button} text-sm py-1`, 'height')), `a link, ${button}`).toBeGreaterThanOrEqual(44);
    }
  });

  test('fonts are served by the app', async ({ page }) => {
    const external: string[] = [];
    page.on('request', request => {
      if (/fonts\.(googleapis|gstatic)\.com/.test(request.url())) external.push(request.url());
    });
    await page.reload();
    const loaded = await page.evaluate(async () => {
      const faces = await Promise.all(
        ['Cinzel Variable', 'Inter Variable'].map(name => document.fonts.load(`700 16px "${name}"`)));
      return faces.map(face => face.length > 0);
    });
    expect(loaded).toEqual([true, true]);
    expect(external).toEqual([]);
    expect(await styleOf(page, 'h1', '', 'font-family')).toContain('Cinzel Variable');
  });

  test('secondary text meets WCAG AA on both surfaces', async ({ page }) => {
    const ratios = await page.evaluate(() => {
      const context = document.createElement('canvas').getContext('2d')!;
      const luminance = (name: string) => {
        context.fillStyle = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
        context.fillRect(0, 0, 1, 1);
        const [r, g, b] = [...context.getImageData(0, 0, 1, 1).data].slice(0, 3)
          .map(v => v / 255).map(v => v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
        return 0.2126 * r + 0.7152 * g + 0.0722 * b;
      };
      const text = luminance('--color-gray-500') + 0.05;
      return ['--color-wow-card', '--color-wow-accent'].map(name => text / (luminance(name) + 0.05));
    });
    for (const ratio of ratios) expect(ratio).toBeGreaterThanOrEqual(4.5);
  });

  test('zoom is allowed and reduced motion is respected', async ({ page }) => {
    await expect(page.locator('meta[name=viewport]')).toHaveAttribute('content', 'width=device-width, initial-scale=1.0');
    await page.emulateMedia({ reducedMotion: 'reduce' });
    const duration = await styleOf(page, 'div', 'animate-marquee', 'animation-duration');
    expect(parseFloat(duration)).toBeLessThan(0.01);
  });
});

test('nobody uses a colour that the design does not have: it paints nothing', () => {
  const theme = readFileSync('src/index.css', 'utf8'), ours = [...theme.matchAll(/--color-((?:wow|midnight)-[a-z]+):/g)].map(([, name]) => name);
  const files = readdirSync('src', { recursive: true, encoding: 'utf8' }).filter((name) => /\.tsx?$/.test(name)).map((name) => name.replace(/\\/g, '/'));
  const found = files.filter((name) => {
    const used = [...readFileSync(join('src', name), 'utf8').matchAll(/\b(?:bg|text|border|ring|from|via|to|accent)-((?:wow|midnight)-[a-z]+|accent-primary)/g)].map(([, colour]) => colour);
    return used.some((colour) => !ours.includes(colour)) || /\bform-checkbox\b/.test(readFileSync(join('src', name), 'utf8'));
  });

  expect(ours).toContain('wow-gold');
  expect(files.length).toBeGreaterThan(100);
  expect(found).toEqual([]);
});

test('an icon of the web is drawn, and no emoji that each device draws in its own way', () => {
  const files = readdirSync('src', { recursive: true, encoding: 'utf8' }).filter((name) => /\.tsx?$/.test(name)).map((name) => name.replace(/\\/g, '/'));
  // As they are, and as their code: \uD83C\uDFAE, \u2705
  const emoji = /[\u{1F000}-\u{1FAFF}\u2600-\u27BF\u2B50\u23E9-\u23FF\u2139]|\\uD83[C-E]|\\u2[67][0-9A-F]{2}/u;
  const found = files.filter((name) => emoji.test(readFileSync(join('src', name), 'utf8').replace(/\u2713/g, '')));

  const ofDiscordToo = ['components/NotificationBell.tsx', 'utils/boostSteps.ts', 'utils/status.ts', 'pages/CustomOrderForm.tsx'];  // the last one writes the message that the admins read there
  // The ones from before, which only become fewer
  const left = ['pages/admin/tabs/AnalyticsTab.tsx', 'pages/admin/tabs/ReviewsTab.tsx'];
  expect(files.length).toBeGreaterThan(100);
  expect(found.filter((name) => ![...ofDiscordToo, ...left].includes(name))).toEqual([]);

  // Nor one that is drawn by hand: they are of lucide, but for the loader and the one of Discord
  const byHand = files.filter((name) => readFileSync(join('src', name), 'utf8').includes('<svg'));
  const ofOurs = ['components/InfinityLoader.tsx', 'components/JoinDiscord.tsx'];
  const still = [
    'components/EmptyState.tsx', 'components/ScreenshotGrid.tsx', 'pages/admin/tabs/OperationsTab.tsx',
  ];
  expect(byHand.filter((name) => ![...ofOurs, ...still].includes(name))).toEqual([]);
});

test('one word for one thing, with its capitals: a menu says Choose, and what an order costs is its Total', () => {
  const files = readdirSync('src', { recursive: true, encoding: 'utf8' }).filter((name) => /\.tsx?$/.test(name)).map((name) => name.replace(/\\/g, '/'));
  const with_ = (rule: RegExp) => files.filter((name) => rule.test(readFileSync(join('src', name), 'utf8')));

  expect(with_(/<option\b[^>]*>[^<]*\bSelect\b|placeholder=["'{][^>]*\bSelect\b/), 'Choose ...').toEqual([]);
  expect(with_(/Keep it["'`<]/), 'Keep It').toEqual([]);
  expect(with_(/Still to (?:choose|write)/), 'Still missing').toEqual([]);  // of what is chosen and of what is written
  expect(with_(/Confirm refund|Sign out everywhere/), 'Confirm Refund, Sign Out Everywhere').toEqual([]);
  expect(with_(/>Total (?:Gold|Price|Gold Price)<|["'`]Total (?:Gold|Price|Gold Price)["'`]/), 'Total').toEqual([]);
});

test('a figure of gold takes its colour from goldColor, and has none of its own', () => {
  const files = readdirSync('src', { recursive: true, encoding: 'utf8' }).filter((name) => /\.tsx$/.test(name)).map((name) => name.replace(/\\/g, '/'));
  // A price of the shop, and gold that somebody trades, mails or is paid: it is always some, and it is theirs
  const NEVER_NONE = [
    'components/BundleCard', 'pages/BundleDetail', 'pages/Raids', 'pages/ServiceDetail', 'components/raids/BuySeat', 'components/TradeStep', 'components/HandOver',
    'components/PaidToAdvertiser', 'components/addon/ArrivedMail', 'components/addon/GoldByMail', 'components/MyPayouts', 'pages/admin/tabs/ActivePayouts',
  ].map((name) => `${name}.tsx`);
  const from = /goldColor\(|priceColor\(/, found: string[] = [], without = new Set<string>();
  let figures = 0;
  for (const name of files) {
    const code = readFileSync(join('src', name), 'utf8'), say = (what: string) => found.push(`${name}: ${what.replace(/\s+/g, ' ').slice(0, 110)}`);
    // The cards and the lines of a panel, and an amount alone. A sentence with an amount has the colour of what it says, and an old price is crossed out
    for (const [card] of code.matchAll(/<(?:StatCard|DetailRow)\b(?:[^>]|=>)*?\/?>/g)) {
      if (!/value=\{[^}]*(?:formatGold|goldPaid|orderPrice|figure)\(/.test(card) || /value=\{`\$\{formatGold\([^{}]*\)\}[^`]/.test(card)) continue;
      figures++;
      if (!from.test(card) && !(card.startsWith('<DetailRow') && /\sgold(?=\s|\/)/.test(card))) say(card);
    }
    const ALONE = /<(span|div|p|strong|td|dd)(?: className=(?:"[^"]*"|\{(?:[^{}]|\{[^{}]*\})*\}))?>\s*\{(?:formatGold|goldPaid|orderPrice)\([^{}]*\)\}\s*<\/\1>/g;
    for (const [amount] of code.matchAll(ALONE)) {
      if (amount.includes('line-through')) continue;
      figures++;
      if (from.test(amount)) continue;
      if (NEVER_NONE.includes(name) && /\btext-wow-gold\b/.test(amount)) without.add(name);
      else say(amount);
    }
  }

  expect(figures).toBeGreaterThan(70);
  expect(found).toEqual([]);
  expect([...without].sort()).toEqual([...NEVER_NONE].sort());
});

test('each thing is taken from where it is made, and no page gives again what is of another', () => {
  // But for the two doors of a folder, which are for that
  const files = readdirSync('src', { recursive: true, encoding: 'utf8' }).filter((name) => /\.tsx?$/.test(name)).map((name) => name.replace(/\\/g, '/'))
    .filter((name) => !name.endsWith('/index.ts') && name !== 'services/api.ts');
  const again = files.flatMap((name) => {
    const code = readFileSync(join('src', name), 'utf8');
    const names = (list: string) => list.split(',').map((one) => one.trim().replace(/^type /, '').split(' as ').pop()!).filter(Boolean);
    const taken = [...code.matchAll(/^import (?:type )?(?:\w+, )?\{([^}]*)\} from/gm)].flatMap(([, list]) => names(list));
    return [
      ...[...code.matchAll(/^export (?:type )?(?:\*|\{[^}]*\}) from .*$/gm)].map(([line]) => `${name}: ${line}`),
      ...[...code.matchAll(/^export (?:type )?\{([^}]*)\}(?! from)/gm)].flatMap(([, list]) => names(list)).filter((one) => taken.includes(one)).map((one) => `${name}: ${one}`),
    ];
  });

  expect(files.length).toBeGreaterThan(100);
  expect(again).toEqual([]);
});

/** The panels of the boosters and of the advertisers, with what they share with nobody else. */
const PANELS = ['pages/booster', 'pages/advertiser', 'components/booster', 'components/advertiser', 'components/MyPayouts.tsx'];

test('in the panels of the boosters and of the advertisers the buttons and the boxes are the ones of the design, and a date is not one of the API', () => {
  const files = readdirSync('src', { recursive: true, encoding: 'utf8' }).filter((name) => /\.tsx$/.test(name)).map((name) => name.replace(/\\/g, '/')).filter((name) => PANELS.some((one) => name.startsWith(one)));
  const wrong = files.flatMap((name) => {
    const code = readFileSync(join('src', name), 'utf8');
    return [
      ['a button with a colour of its own', /bg-(?:green|emerald|yellow|orange|blue|purple)-\d00(?!\/)/], ['a box that is grey', /<(?:input|select|textarea)[^>]*bg-(?:gray|wow)-|bg-(?:gray-700|wow-accent)(?:\/50)? border border-gray-600/s],
      ['the date of the API', /dataKey="period"|\{point\.period\}/], ['three points in one sign', /…/],
    ].filter(([, pattern]) => (pattern as RegExp).test(code)).map(([what]) => `${name}: ${what}`);
  });

  expect(files.length).toBeGreaterThan(25);
  expect(wrong).toEqual([]);
});
