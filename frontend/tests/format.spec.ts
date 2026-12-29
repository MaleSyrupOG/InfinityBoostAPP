import { test, expect } from '@playwright/test';
import { formatDate, formatDateTime, formatGold, formatGoldCompact, formatQuotedGold, utcDate } from '../src/utils/format';

test('gold uses one English format', () => {
  expect(formatGold(0)).toBe('0g');
  expect(formatGold(8125)).toBe('8,125g');
  expect(formatGold(40625)).toBe('40,625g');
  expect(formatQuotedGold(0)).toBe('TBD');
  expect(formatQuotedGold(50000)).toBe('50,000g');
});

test('compact gold is only a summary', () => {
  expect(formatGoldCompact(950)).toBe('950 gold');
  expect(formatGoldCompact(50000)).toBe('50K gold');
  expect(formatGoldCompact(1500000)).toBe('1.5M gold');
});

test('dates use English month names, and a time without a zone is UTC', () => {
  expect(formatDate('2026-12-23T12:13:00')).toBe('Dec 23, 2026');
  expect(formatDateTime('2026-12-23T12:13:00')).toMatch(/^Dec 2[34], \d\d:\d3 [AP]M$/);
  for (const zone of ['Z', '+00:00', '-00:00']) {
    expect(formatDateTime('2026-12-23T12:13:00')).toBe(formatDateTime(`2026-12-23T12:13:00${zone}`));
  }
  expect(utcDate('2026-12-23T12:13:00').getTime()).toBe(Date.UTC(2026, 11, 23, 12, 13));
  expect(utcDate('2026-12-23T12:13:00+02:00').getTime()).toBe(Date.UTC(2026, 11, 23, 10, 13));
});
