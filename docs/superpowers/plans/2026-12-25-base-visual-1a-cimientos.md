# Base visual 1A · Cimientos

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Corregir las causas globales de incoherencia para que las 42 pantallas mejoren sin rediseñarlas una a una.

**Architecture:** Las clases globales pasan a capas de CSS, de modo que las utilidades de Tailwind vuelven a tener prioridad. Fuentes, contraste, formatos y colores de estado quedan definidos en un solo sitio cada uno.

**Tech Stack:** React 19, Tailwind CSS 4, Vite 7, Playwright 1.59, Fontsource 6

**Spec:** [2026-12-25-base-visual-design.md](../specs/2026-12-25-base-visual-design.md)

## Global Constraints

- Rama `codex/entorno-local-aislado`, commits locales, sin push ni pull request.
- Interfaz en inglés. Números y fechas siempre en `en-US`.
- Sin cambios en API, base de datos, bot, Companion ni addons.
- No ejecutar `local/manage.py check` ni definir `IB_DISPOSABLE_DEMO` sobre la demo del usuario.
- Mensajes de commit en inglés con las líneas de atribución de la sesión.

Todos los comandos se ejecutan en Git Bash desde `frontend/`, con esta variable:

```bash
export LOCAL_CHROMIUM=$(cygpath -m "$(ls ~/AppData/Local/ms-playwright/chromium-1223/*/chrome.exe | head -1)")
```

---

### Task 1: Capas de CSS

**Files:**
- Modify: `src/index.css` (reglas `body`, `h1, h2`, `.btn-primary`, `.btn-secondary`, `.card`, `.input`, `.select`)
- Test: `tests/visual-foundations.spec.ts`

**Interfaces:**
- Produces: las cinco clases globales admiten utilidades encima, por ejemplo `className="input pl-9"`.

- [x] **Step 1: Escribir la prueba que falla**

```ts
import { test, expect, type Page } from '@playwright/test';

async function styleOf(page: Page, tag: string, className: string, property: string) {
  return page.evaluate(([tag, className, property]) => {
    const element = document.createElement(tag);
    element.className = className;
    document.body.append(element);
    const value = getComputedStyle(element).getPropertyValue(property);
    element.remove();
    return value;
  }, [tag, className, property]);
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
});
```

- [x] **Step 2: Comprobar que falla**

Run: `npx playwright test --config playwright.mock.config.ts tests/visual-foundations.spec.ts`
Expected: falla `utilities override the shared classes` con `16px` en lugar de `36px`.

- [x] **Step 3: Mover las reglas a sus capas**

En `src/index.css`, sustituir las reglas sueltas por estas:

```css
@layer base {
  body {
    @apply bg-wow-bg text-white;
    font-family: var(--font-body);
  }

  h1, h2 {
    font-family: var(--font-display);
  }
}

@layer components {
  .btn-primary {
    @apply bg-wow-gold text-black font-bold py-2.5 px-5 rounded-lg hover:bg-yellow-400 transition-all duration-300 shadow-[0_0_15px_rgba(255,209,0,0.15)] hover:shadow-[0_0_25px_rgba(255,209,0,0.3)] hover:-translate-y-0.5 active:translate-y-0;
  }

  .btn-secondary {
    @apply bg-midnight-purple text-white font-bold py-2.5 px-5 rounded-lg hover:bg-midnight-ethereal transition-all duration-300 shadow-[0_0_15px_rgba(168,85,247,0.15)] hover:shadow-[0_0_25px_rgba(168,85,247,0.3)] hover:-translate-y-0.5 active:translate-y-0;
  }

  .card {
    @apply bg-wow-card rounded-xl p-6 shadow-xl border border-midnight-void/30;
  }

  .input,
  .select {
    @apply bg-midnight-deep border border-midnight-purple/30 rounded-lg px-4 py-2.5 w-full focus:outline-none focus:border-midnight-ethereal focus:ring-2 focus:ring-midnight-ethereal/50 transition-all duration-200;
  }
}
```

- [x] **Step 4: Comprobar que pasa**

Run: el comando del Step 2. Expected: 2 passed.

- [x] **Step 5: Revisar el efecto en las pantallas**

Compilar y capturar las 42 rutas en los dos tamaños. Comparar con las capturas de la auditoría. Corregir en este commit cualquier utilidad que antes no se aplicaba y ahora empeore la pantalla.

- [x] **Step 6: Commit**

```bash
git add src tests/visual-foundations.spec.ts
git commit -m "fix: let page utilities override the shared control styles"
```

### Task 2: Fuentes propias, contraste, movimiento y zoom

**Files:**
- Modify: `package.json`, `package-lock.json`, `src/main.tsx`, `src/index.css`, `index.html`
- Modify: archivos con `text-gray-600` (26 usos)
- Test: `tests/visual-foundations.spec.ts`

**Interfaces:**
- Consumes: `styleOf` de la tarea 1.
- Produces: `--font-display`, `--font-body` y `--color-gray-500` con contraste AA.

- [x] **Step 1: Añadir las pruebas dentro del mismo `describe`**

```ts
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
```

- [x] **Step 2: Comprobar que fallan las tres**

Run: `npx playwright test --config playwright.mock.config.ts tests/visual-foundations.spec.ts`
Expected: 2 passed, 3 failed.

- [x] **Step 3: Instalar e importar las fuentes**

```bash
npm install @fontsource-variable/cinzel@6.0.0 @fontsource-variable/inter@6.0.0
```

En `src/main.tsx`, antes de `import './index.css'`:

```ts
import '@fontsource-variable/cinzel/wght.css'
import '@fontsource-variable/inter/wght.css'
```

En `index.html`, borrar los dos `preconnect` a Google Fonts y su `stylesheet`, y dejar el viewport así:

```html
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
```

- [x] **Step 4: Ajustar tema y movimiento en `src/index.css`**

En `@theme`, sustituir las dos fuentes y añadir el gris:

```css
  --font-display: 'Cinzel Variable', Georgia, serif;
  --font-body: 'Inter Variable', system-ui, -apple-system, sans-serif;
  --color-gray-500: #868e9c;
```

Al final del archivo:

```css
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after {
    animation-duration: 0.01ms !important;
    animation-iteration-count: 1 !important;
    transition-duration: 0.01ms !important;
    scroll-behavior: auto !important;
  }
}
```

Unificar el gris más oscuro:

```bash
grep -rlE '\btext-gray-600\b' --include=*.tsx src | xargs sed -i -E 's/\btext-gray-600\b/text-gray-500/g'
```

- [x] **Step 5: Comprobar y hacer commit**

Run: el comando del Step 2, `npm run build` y `npm audit --omit=dev --audit-level=high`.
Expected: 5 passed, compilación correcta y auditoría con código 0.

```bash
git add package.json package-lock.json index.html src tests/visual-foundations.spec.ts
git commit -m "fix: self-host fonts and meet contrast, zoom and motion preferences"
```

### Task 3: Un formato para oro y fechas

**Files:**
- Create: `src/utils/format.ts`
- Modify: `src/utils/admin.ts`, `src/pages/booster/shared/boosterHelpers.ts`, `src/pages/advertiser/shared/advertiserHelpers.ts` y los archivos que definen o importan `formatGold` o `formatDate`
- Test: `tests/format.spec.ts`

**Interfaces:**
- Produces: `formatGold(amount: number): string`, `formatGoldCompact(amount: number): string`, `formatQuotedGold(amount: number): string`, `formatDate(value: string): string`, `formatDateTime(value: string): string`

- [x] **Step 1: Escribir la prueba que falla**

```ts
import { test, expect } from '@playwright/test';
import { formatDate, formatDateTime, formatGold, formatGoldCompact, formatQuotedGold } from '../src/utils/format';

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

test('dates use English month names', () => {
  expect(formatDate('2026-12-23T16:13:00')).toBe('Dec 23, 2026');
  expect(formatDateTime('2026-12-23T16:13:00')).toBe('Dec 23, 04:13 PM');
});
```

- [x] **Step 2: Comprobar que falla**

Run: `npx playwright test --config playwright.mock.config.ts tests/format.spec.ts`
Expected: error `Cannot find module '../src/utils/format'`.

- [x] **Step 3: Crear `src/utils/format.ts`**

```ts
const LOCALE = 'en-US'
const compact = new Intl.NumberFormat(LOCALE, { notation: 'compact', maximumFractionDigits: 1 })

export function formatGold(amount: number): string {
  return `${amount.toLocaleString(LOCALE)}g`
}

/** Catalog summaries only. Orders and payments always show the exact amount. */
export function formatGoldCompact(amount: number): string {
  return `${compact.format(amount)} gold`
}

/** A zero price means that staff has not quoted the order yet. */
export function formatQuotedGold(amount: number): string {
  return amount === 0 ? 'TBD' : formatGold(amount)
}

export function formatDate(value: string): string {
  return new Date(value).toLocaleDateString(LOCALE, { month: 'short', day: 'numeric', year: 'numeric' })
}

export function formatDateTime(value: string): string {
  return new Date(value).toLocaleDateString(LOCALE, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })
}
```

- [x] **Step 4: Sustituir las copias**

1. Quitar la unidad escrita a mano detrás del formato:

```bash
grep -rlE 'formatGold\([^{}]*\)\}g\b' --include=*.ts --include=*.tsx src | xargs perl -pi -e 's/(formatGold\([^{}]*\)\})g\b/$1/g'
```

2. Borrar las definiciones locales de `formatGold` que lista `grep -rnE '(function|const) formatGold\b' src` e importar la función desde `utils/format`.
3. `Services.tsx` y `ServicesFilters.tsx` usan `formatGoldCompact` en las tarjetas y filtros. `ServiceDetail.tsx` pasa a `formatGold`, porque ahí se decide la compra.
4. En booster, los precios de pedidos usan `formatQuotedGold` y los cobros usan `formatGold`.
5. Las tres copias de `formatDate` con hora pasan a `formatDateTime`.

- [x] **Step 5: Comprobar y hacer commit**

Run: `npx tsc --noEmit -p .`, `npx playwright test --config playwright.mock.config.ts` y `grep -rnE "(function|const) formatGold\b|formatGold\([^{}]*\)\}g\b|toLocale(Date|Time)?String\(\)" src | grep -v utils/format.ts`
Expected: sin errores de tipos, batería completa en verde y búsqueda sin resultados. El proyecto no tiene tipos de Node, así que la guarda es una búsqueda y no una prueba. Si una prueba esperaba un formato anterior, actualizar solo el texto esperado y conservar el importe.

```bash
git add src tests
git commit -m "refactor: format gold and dates from one place"
```

### Task 4: Un color por estado

**Files:**
- Create: `src/utils/status.ts`, `src/components/ui/StatusBadge.tsx`
- Modify: `src/utils/admin.ts`, los dos `*Helpers.ts` y los archivos que usan `getStatusColor`, `statusConfig` o `assemblyStatusConfig`
- Test: `tests/status.spec.ts`

**Interfaces:**
- Produces: `orderStatus(status: string, audience?: 'staff' | 'customer'): StatusStyle`, `assemblyStatus(status: string): StatusStyle`, `teamStatusToShow(order): string | null`, `interface StatusStyle { label: string; className: string }`, `<StatusBadge status kind? audience? size? />` y `<TeamStatusBadge order />`
- Añadido al ejecutar: el cliente lee «Pending Payment», «Payment Confirmed» y «Finding Booster», los textos de su barra de progreso, con el mismo color. La etiqueta de equipo se oculta cuando repite el estado del pedido

- [x] **Step 1: Escribir la prueba que falla**

```ts
import { test, expect } from '@playwright/test';
import { assemblyStatus, orderStatus } from '../src/utils/status';

test('each order status has its own label and color', () => {
  const states = ['pending', 'confirmed', 'rolling', 'in_progress', 'completed', 'cancelled'];
  expect(states.map(state => orderStatus(state).label))
    .toEqual(['Pending', 'Confirmed', 'Rolling', 'In Progress', 'Completed', 'Cancelled']);
  expect(new Set(states.map(state => orderStatus(state).className)).size).toBe(states.length);
});

test('orders and teams share the color of a common status', () => {
  for (const state of ['in_progress', 'completed']) {
    expect(assemblyStatus(state).className).toBe(orderStatus(state).className);
  }
});

test('an unknown status stays readable', () => {
  expect(orderStatus('on_hold').label).toBe('On Hold');
});
```

- [x] **Step 2: Comprobar que falla**

Run: `npx playwright test --config playwright.mock.config.ts tests/status.spec.ts`
Expected: error `Cannot find module '../src/utils/status'`.

- [x] **Step 3: Crear el mapa y la etiqueta**

`src/utils/status.ts`:

```ts
export interface StatusStyle { label: string; className: string }

const ORDER: Record<string, StatusStyle> = {
  pending: { label: 'Pending', className: 'bg-yellow-500/20 text-yellow-400' },
  confirmed: { label: 'Confirmed', className: 'bg-blue-500/20 text-blue-400' },
  rolling: { label: 'Rolling', className: 'bg-purple-500/20 text-purple-400' },
  in_progress: { label: 'In Progress', className: 'bg-orange-500/20 text-orange-400' },
  completed: { label: 'Completed', className: 'bg-green-500/20 text-green-400' },
  cancelled: { label: 'Cancelled', className: 'bg-red-500/20 text-red-400' },
}

const ASSEMBLY: Record<string, StatusStyle> = {
  assembling: { label: 'Assembling', className: 'bg-yellow-500/20 text-yellow-400' },
  ready: { label: 'Ready', className: 'bg-blue-500/20 text-blue-400' },
  in_progress: ORDER.in_progress,
  completed: ORDER.completed,
}

function fallback(status: string): StatusStyle {
  const label = status.split('_').map(word => word.charAt(0).toUpperCase() + word.slice(1)).join(' ')
  return { label, className: 'bg-gray-500/20 text-gray-400' }
}

export const orderStatus = (status: string): StatusStyle => ORDER[status] ?? fallback(status)
export const assemblyStatus = (status: string): StatusStyle => ASSEMBLY[status] ?? fallback(status)
```

`src/components/ui/StatusBadge.tsx`:

```tsx
import { assemblyStatus, orderStatus } from '../../utils/status'

interface StatusBadgeProps {
  status: string
  kind?: 'order' | 'assembly'
}

export default function StatusBadge({ status, kind = 'order' }: StatusBadgeProps) {
  const { label, className } = kind === 'assembly' ? assemblyStatus(status) : orderStatus(status)
  return (
    <span className={`inline-flex items-center whitespace-nowrap rounded px-2 py-0.5 text-xs font-medium ${className}`}>
      {label}
    </span>
  )
}
```

- [x] **Step 4: Sustituir los mapas anteriores**

Reemplazar cada etiqueta de estado de `Dashboard`, `OrderLookup`, `admin/OrderDetail`, `OrdersTab`, `StatsTab`, `advertiser/MyOrdersPage`, `RollingPage` y `OrderDetailPanel` por `<StatusBadge status={order.status} />` o `<StatusBadge kind="assembly" status={order.assembly_status} />`. Donde solo se use el texto o el color, llamar a `orderStatus`. Borrar `getStatusColor`, `statusConfig` y `assemblyStatusConfig`.

Run: `grep -rnE 'getStatusColor|statusConfig|assemblyStatusConfig' src`
Expected: sin resultados.

- [x] **Step 5: Comprobar y hacer commit**

Run: `npx tsc --noEmit -p .` y `npx playwright test --config playwright.mock.config.ts`
Expected: sin errores y batería completa en verde.

```bash
git add src tests
git commit -m "refactor: give every order status one label and color"
```

### Task 5: Verificación del conjunto

- [x] **Step 1:** Ejecutar en paralelo la comprobación de tipos de las pruebas (comando de `ci.yml`), `npm run build` y la batería simulada completa.
- [x] **Step 2:** Ejecutar las pruebas con API real en un proyecto de Compose temporal, separado de la demo.
- [x] **Step 3:** Actualizar la demo con `Iniciar-local.cmd`, confirmar que conserva 20 pedidos y capturar las 42 pantallas en los dos tamaños.
- [x] **Step 4:** Entregar al usuario la comparación antes y después, con cualquier diferencia pendiente para 1B.

## Resultado de la verificación (2026-12-26)

- Tipos de la aplicación y de las pruebas, compilación de producción y auditoría de dependencias: sin errores.
- Batería simulada: 220 pruebas pasan.
- Pruebas con API real en un proyecto de Compose desechable (`ib-verify`), con la demo parada: 8 sin etiqueta, 1 `@team` y 1 `@payout`, cada tanda sobre una base nueva. Antes, comprobación de servicio, bot y métricas.
- La demo conserva 20 pedidos y 8 usuarios y sirve la web nueva.
- Comparación de 42 pantallas a 1440 px y 390 px, fuera del repositorio: `outputs/Comparacion-base-visual-1A/index.html`.

Pendiente para los planes siguientes: 23 pantallas de panel sin `h1` (1C), el botón «+ Add SLA Rule» parte en dos líneas (1B) y «Orders by Status» sigue el orden de la API y no el del ciclo del pedido (1D).
