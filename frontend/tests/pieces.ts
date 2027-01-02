import { build } from 'esbuild';
import type { Page } from '@playwright/test';

declare const process: { cwd(): string };

/** Shows a piece of components/ui alone, over a page of the app, which gives it its styles. For what no page does with it yet, or only one that is
 *  hard to reach. `code` draws it with show(...), and imports from src (`~`). esbuild comes with Vite. */
export async function show(page: Page, code: string) {
  const contents = `
    import { createRoot } from 'react-dom/client';
    import { MemoryRouter } from 'react-router';
    ${code.replace(/from '~/g, `from './src`)}
    function show(piece) {
      document.getElementById('root').style.display = 'none';
      const place = document.createElement('main');
      document.body.append(place);
      createRoot(place).render(<MemoryRouter>{piece}</MemoryRouter>);
    }`;
  const { outputFiles } = await build({
    stdin: { contents, resolveDir: process.cwd(), loader: 'tsx' }, bundle: true, write: false, jsx: 'automatic', define: { 'process.env.NODE_ENV': '"production"' },
  });
  await page.goto('/terms');
  await page.getByRole('heading', { level: 1 }).waitFor();
  await page.addScriptTag({ content: outputFiles[0].text });
}
