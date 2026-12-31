import { execFileSync } from 'node:child_process';
import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test } from '@playwright/test';

/** The root of the repository has what the app uses, and its documents name files that are there. What it starts from is written with its
 *  exact version. No page is opened. */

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
  // A copy of the data goes to another folder (scripts/backup.sh). One of before could be here
  for (const copy of ['backups/', '*.dump', '*.sql.gz', '*backup*.sql', 'uploads.tar.gz']) expect(ignored).toContain(copy);
});

test('the guide names every setting without which nothing starts', () => {
  const read = (file: string) => readFileSync(join(ROOT, file), 'utf8');
  const asked = [...new Set([...read('docker-compose.yml').matchAll(/\$\{(\w+):\?/g)].map(([, name]) => name))];
  const table = read('README.md').split('\n').filter((line) => line.startsWith('| `')).join('\n');

  expect(asked.length).toBeGreaterThan(8);
  expect(asked.filter((name) => !table.includes(`\`${name}\``))).toEqual([]);
});

/** Every text file that git keeps, but for the libraries of the addon. */
const files = () => execFileSync('git', ['ls-files', '-z'], { cwd: ROOT, encoding: 'utf8', maxBuffer: 1e8 }).split('\0')
  .filter((file) => file && existsSync(join(ROOT, file)) && !file.includes('/libs/') && !/\.(png|jpe?g|ico|webp|svg|blp|tga|ttf|woff2?|zip)$/.test(file))
  .map((file) => ({ file, text: readFileSync(join(ROOT, file), 'utf8') }));

test('no file says where a server of ours is', () => {
  // The ones of a private network, of this computer, of the examples (RFC 5737) and of Cloudflare, which publishes them, are no server of ours
  const ofNobody = /^(0|10|127|169\.254|172\.(1[6-9]|2\d|3[01]|6[4-9]|7[01])|192\.168|192\.0\.2|198\.51\.100|203\.0\.113|255)\./;
  const found = files().filter(({ file }) => !['backend/app/middleware.py', 'frontend/tests/repository.spec.ts'].includes(file)).flatMap(({ file, text }) =>
    [...text.matchAll(/(?<![\d.])(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)(?![\d.])|\broot@[\w.-]+/g)]
      .map(([address]) => address).filter((address) => !ofNobody.test(address)).map((address) => `${file}: ${address}`));

  expect(found).toEqual([]);
});

test('everything that is downloaded to make the app or to test it has its exact version', () => {
  const made = files().filter(({ file }) => /(^|\/)Dockerfile|compose.*\.ya?ml$|^local\/.*\.ya?ml$|^\.github\/workflows\//.test(file));
  const images = made.flatMap(({ file, text }) => [...text.matchAll(/^(?:FROM|\s+image:) +(\S+)/gm)].map(([, image]) => ({ file, image })));
  // The names of the ones that are made here, and of the first part of a Dockerfile
  const ours = /^(ib-local-[\w-]+:dev|base|test|builder)$/;

  expect(images.filter(({ image }) => !ours.test(image)).length).toBeGreaterThan(12);
  expect(images.filter(({ image }) => !ours.test(image) && !/:[\w.-]*\d+\.\d+[\w.-]*@sha256:[0-9a-f]{64}$/.test(image))).toEqual([]);

  const steps = made.flatMap(({ file, text }) => [...text.matchAll(/uses: +(\S+)/g)].map(([, action]) => ({ file, action })));
  expect(steps.length).toBeGreaterThan(5);
  expect(steps.filter(({ action }) => !/@[0-9a-f]{40}$/.test(action))).toEqual([]);

  const installed = made.flatMap(({ file, text }) => [...text.matchAll(/(?:pip install|npm install -g) +([a-z][\w-]*\S*)/g)].map(([, name]) => ({ file, name })));
  expect(installed.filter(({ name }) => !/(==|@)\d+\.\d+/.test(name))).toEqual([]);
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
