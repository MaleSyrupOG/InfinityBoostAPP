import { test, expect } from '@playwright/test';
import {
  counted, formatDate, formatDateTime, formatDay, formatDuration, formatGold, formatMoment, formatPercent, formatQuotedGold, showTimes, timeAgo, utcDate,
} from '../src/utils/format';

test('gold uses one English format', () => {
  expect(formatGold(0)).toBe('0g');
  expect(formatGold(8125)).toBe('8,125g');
  expect(formatGold(40625)).toBe('40,625g');
  expect(formatQuotedGold(0)).toBe('TBD');
  expect(formatQuotedGold(50000)).toBe('50,000g');
});

test('dates use English month names, and a time without a zone is UTC', () => {
  expect(formatDate('2026-12-23T12:13:00')).toBe('Dec 23, 2026');
  expect(formatDateTime('2024-12-23T12:13:00')).toMatch(/^Dec 2[34], 2024, \d\d:\d3 [AP]M$/);
  for (const zone of ['Z', '+00:00', '-00:00']) {
    expect(formatDateTime('2026-12-23T12:13:00')).toBe(formatDateTime(`2026-12-23T12:13:00${zone}`));
  }
  expect(utcDate('2026-12-23T12:13:00').getTime()).toBe(Date.UTC(2026, 11, 23, 12, 13));
  expect(utcDate('2026-12-23T12:13:00+02:00').getTime()).toBe(Date.UTC(2026, 11, 23, 10, 13));
});

test('a moment says its year only when it is not this one, and always if somebody has to act on it', () => {
  const now = new Date(), year = now.getFullYear();
  const june = (of: number) => `${of}-06-15T12:13:00`;  // far from the end of a year, in any zone

  expect(formatDateTime(june(year))).toMatch(/^Jun 1[56], \d\d:\d3 [AP]M$/);
  expect(formatDateTime(june(year), 'numeric')).toMatch(new RegExp(`^Jun 1[56], ${year}, \\d\\d:\\d3 [AP]M$`));
  for (const other of [year - 1, year + 1]) expect(formatDateTime(june(other))).toMatch(new RegExp(`^Jun 1[56], ${other}, \\d\\d:\\d3 [AP]M$`));
});

test('a day without an hour is the same day in every zone, and it is short on the axis of a chart', () => {
  expect(['2026-12-19', '2026-01-01', '2024-02-29'].map((day) => formatDay(day))).toEqual(['Dec 19, 2026', 'Jan 1, 2026', 'Feb 29, 2024']);
  expect(formatDay('2026-12-19', true)).toBe('Dec 19');
});

test('one is one, and the others are many', () => {
  expect([0, 1, 2, 1200].map((count) => counted(count, 'order'))).toEqual(['0 orders', '1 order', '2 orders', '1,200 orders']);
  expect([1, 3].map((count) => counted(count, 'entry', 'entries'))).toEqual(['1 entry', '3 entries']);
  expect(counted(1, 'completed order')).toBe('1 completed order');
});

test('a percentage has the decimals that it needs, and a change its sign', () => {
  expect([15, 87.5, 6.25, 0, 100, 33.33333].map((value) => formatPercent(value))).toEqual(['15%', '87.5%', '6.25%', '0%', '100%', '33.33%']);
  expect(formatPercent(0.875 * 100)).toBe('87.5%');
  expect([12.5, -3, 0].map((value) => formatPercent(value, true))).toEqual(['+12.5%', '-3%', '0%']);
});

test('how long something lasts is written in one way', () => {
  expect([45, 60, 150, 12.4, 59.7, 1].map(formatDuration)).toEqual(['~45 min', '~1h', '~2h 30m', '~12 min', '~1h', '~1 min']);
  // "~0 min" read as if nothing had been measured
  expect([0, 0.4, 0.9].map(formatDuration)).toEqual(['under 1 min', 'under 1 min', 'under 1 min']);
});

test('how long ago something was is written in one way, and an old day is a date', () => {
  const ago = (minutes: number) => timeAgo(new Date(Date.now() - minutes * 60_000).toISOString().slice(0, -1));

  expect([0, 5, 90, 60 * 24 * 3].map(ago)).toEqual(['just now', '5m ago', '1h ago', '3d ago']);
  expect(ago(60 * 24 * 30)).toMatch(/^[A-Z][a-z]{2} \d{1,2}, 20\d\d$/);
});

test('a time of Discord is read on the clock of who reads it, and what only looks like one stays as it was written', () => {
  expect(showTimes('It starts <t:4071067200:f>.')).toBe(`It starts ${formatMoment('2099-01-02T20:00:00Z')}.`);
  for (const mark of ['<t:99999999999999:f>', `<t:${'9'.repeat(400)}:R>`]) expect(showTimes(`Before ${mark}, or later`)).toBe(`Before ${mark}, or later`);
});
