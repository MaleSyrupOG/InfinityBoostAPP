import { existsSync, readFileSync } from 'node:fs';
import { expect, test } from '@playwright/test';
import { withTheApi } from '../serveHeaders';

/** What the static server says with each page (serve.json): the browser can talk to the API of this build, and to no other. No page is opened. */

const WRITTEN = readFileSync('serve.json', 'utf8');

const policy = (api?: string, live?: string): Record<string, string[]> => {
  const { headers } = JSON.parse(withTheApi(WRITTEN, { VITE_API_URL: api, VITE_WS_URL: live }));
  const { value } = headers[0].headers.find(({ key }: { key: string }) => key === 'Content-Security-Policy');
  return Object.fromEntries(value.split('; ').map((part: string) => part.split(' ')).map(([name, ...allowed]: string[]) => [name, allowed]));
};

test('the pages can call the API that they were built for, in any domain', () => {
  const { 'connect-src': calls, 'img-src': pictures } = policy('https://api.boost.example', 'wss://live.boost.example:8443/ws');

  expect(calls).toEqual(["'self'", 'https://api.boost.example', 'wss://live.boost.example:8443']);
  expect(pictures).toEqual(["'self'", 'https://cdn.discordapp.com', 'https://api.boost.example', 'data:', 'blob:']);
});

test('an API that is in the website itself needs no other address', () => {
  for (const api of ['/api', undefined]) expect(policy(api, undefined)['connect-src']).toEqual(["'self'"]);
});

test('no address of a website is written in it, and the build is the one that makes the file', () => {
  expect(WRITTEN).not.toContain('infinityboost');
  for (const image of ['Dockerfile', '../whitelabel/templates/Dockerfile.frontend']) {
    expect(existsSync(image)).toBe(true);
    expect(readFileSync(image, 'utf8')).not.toMatch(/^COPY .*serve\.json/m);
  }
});
