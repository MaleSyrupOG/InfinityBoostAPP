import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test } from '@playwright/test';

/** The root of the repository has what the app uses, and its documents name files that are there. No page is opened. */

const ROOT = '..';

test('what the app does not use is not there, and the notes of the tools stay out', () => {
  expect(['ideas.txt', 'todos.txt', 'progress.txt', 'favico.ico'].filter((path) => existsSync(join(ROOT, path)))).toEqual([]);

  // One addon, ours, and no papers or packages beside it. Its libraries can bring a .toc of their own
  const addon = readdirSync(join(ROOT, 'addon'), { recursive: true, encoding: 'utf8' }).map((file) => file.replace(/\\/g, '/'));
  expect(addon.filter((file) => /^[^/]+\.(pdf|zip)$/.test(file) || (file.endsWith('.toc') && !file.includes('/libs/'))))
    .toEqual(['InfinityBoostTools/InfinityBoostTools.toc']);

  // The tools still write these on the computer of whoever uses them
  const ignored = readFileSync(join(ROOT, '.gitignore'), 'utf8').split('\n');
  for (const folder of ['.planning/', '_bmad-output/']) expect(ignored).toContain(folder);
});

test('no document links to a file that is not there', () => {
  const inside = (folder: string) => readdirSync(join(ROOT, folder), { recursive: true, encoding: 'utf8' })
    .filter((file) => file.endsWith('.md')).map((file) => join(folder, file));
  const documents = ['README.md', 'local/README.md', 'whitelabel/README.md', 'addon/SETUP_GUIDE.md', 'addon/DISCORD_GUIDE.md', ...inside('docs')];

  const text = (document: string) => readFileSync(join(ROOT, document), 'utf8').replace(/^```[\s\S]*?^```/gm, '');  // without the code
  const links = documents.flatMap((document) => [...text(document).matchAll(/(?:\]\(|(?:src|href)=")([^)"#\s]+)/g)]
    .map(([, target]) => ({ document, target }))).filter(({ target }) => !/^[a-z]+:/.test(target));

  expect(links.length).toBeGreaterThan(20);
  expect(links.filter(({ document, target }) => !existsSync(join(ROOT, document, '..', target)))).toEqual([]);
});
