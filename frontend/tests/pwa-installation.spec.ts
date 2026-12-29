/// <reference path="./node.d.ts" />
import { readFileSync } from 'node:fs'
import { test, expect, type Page, type ConsoleMessage } from '@playwright/test'

function isNetworkError(text: string): boolean {
  const networkPatterns = [
    'Failed to fetch', 'NetworkError', 'ERR_CONNECTION_REFUSED',
    'net::ERR_', 'Load failed', 'AxiosError', 'Request failed',
    'Network Error', '401', '403', '404', '500',
    'CORS policy', 'Access-Control-Allow-Origin',
  ]
  const lower = text.toLowerCase()
  return networkPatterns.some((p) => lower.includes(p.toLowerCase()))
}

function collectErrors(page: Page) {
  const errors: string[] = []
  page.on('console', (msg: ConsoleMessage) => {
    if (msg.type() === 'error' && !isNetworkError(msg.text())) {
      errors.push(msg.text())
    }
  })
  return errors
}

// ---------------------------------------------------------------------------
// 5.1: Manifest serves required PWA fields with PNG icons
// ---------------------------------------------------------------------------

test.describe('PWA Manifest', () => {
  test('manifest.json is served and contains required fields', async ({ page }) => {
    const response = await page.goto('/manifest.json')
    expect(response).not.toBeNull()
    expect(response!.status()).toBe(200)
    expect(response!.headers()['content-type']).toContain('application/json')

    const manifest = await response!.json()

    expect(manifest.name).toBe('Infinity Boost')
    expect(manifest.short_name).toBe('InfBoost')
    expect(manifest.start_url).toBe('/')
    expect(manifest.display).toBe('standalone')
    expect(manifest.theme_color).toBe('#d4a017')
    expect(manifest.background_color).toBe('#0a0a0f')
  })

  test('manifest contains PNG icons for broad compatibility', async ({ page }) => {
    const response = await page.goto('/manifest.json')
    const manifest = await response!.json()

    const pngIcons = manifest.icons.filter(
      (icon: { type: string }) => icon.type === 'image/png'
    )
    expect(pngIcons.length).toBeGreaterThanOrEqual(2)

    const sizes = pngIcons.map((icon: { sizes: string }) => icon.sizes)
    expect(sizes).toContain('192x192')
    expect(sizes).toContain('512x512')
  })

  test('manifest contains SVG icons', async ({ page }) => {
    const response = await page.goto('/manifest.json')
    const manifest = await response!.json()

    const svgIcons = manifest.icons.filter(
      (icon: { type: string }) => icon.type === 'image/svg+xml'
    )
    expect(svgIcons.length).toBeGreaterThanOrEqual(1)
  })

  test('manifest icon assets are accessible', async ({ page }) => {
    const response = await page.goto('/manifest.json')
    const manifest = await response!.json()

    for (const icon of manifest.icons) {
      const iconResponse = await page.goto(icon.src)
      expect(iconResponse).not.toBeNull()
      expect(iconResponse!.status()).toBe(200)
    }
  })
})

for (const { name, file } of [
  { name: 'the app', file: 'public/manifest.json' },
  { name: 'the copy of a client', file: '../whitelabel/templates/manifest.json.template' },
]) {
  test(`every address of the manifest of ${name} is a page of it`, async ({ page }) => {
    const { start_url, shortcuts } = JSON.parse(readFileSync(file, 'utf8')) as { start_url: string; shortcuts: { name: string; url: string }[] }
    const order = {
      id: 'o1', order_number: 'WOW-0500', status: 'completed', service_name: 'Heroic Raid', total_gold: 5, gold_paid: 5, required_boosters: 1,
      character_name: 'Arthas', character_realm: 'Silvermoon', faction: 'horde', region: 'eu', order_boosters: [],
      created_at: '2026-12-27T10:00:00', updated_at: '2026-12-27T10:00:00',
    }
    const answers: Record<string, unknown> = {
      '/auth/me': { id: 'u1', discord_id: '1', discord_username: 'Someone', role: 'customer', roles: ['customer'], is_guild_member: true, has_seen_walkthrough: true },
      '/orders/': { orders: [order], total: 1, page: 1, page_size: 25 },
    }
    await page.addInitScript(() => localStorage.setItem('token', 'mock-jwt-token'))
    await page.route('http://localhost:8000/**', async (route) => {
      const path = new URL(route.request().url()).pathname
      const headers = {
        'access-control-allow-origin': new URL(page.url()).origin, 'access-control-allow-credentials': 'true',
        'access-control-allow-headers': 'authorization, content-type, x-csrf-token, x-requested-with', 'access-control-allow-methods': '*',
      }
      if (route.request().method() === 'OPTIONS') return route.fulfill({ status: 204, headers })
      const status = path.startsWith('/customer/') ? 404 : 200
      await route.fulfill({ status, headers, contentType: 'application/json', body: JSON.stringify(answers[path] ?? []) })
    })

    expect(shortcuts.length).toBeGreaterThan(0)
    for (const url of [start_url, ...shortcuts.map((shortcut) => shortcut.url)]) {
      await page.goto(url, { waitUntil: 'networkidle' })
      await expect(page.getByRole('heading', { level: 1 }).first(), url).toBeVisible()
      await expect(page.getByRole('heading', { name: 'Page not found' }), url).toHaveCount(0)
    }

    await page.goto(shortcuts.find((shortcut) => shortcut.name === 'My Orders')!.url)
    await expect(page.getByText('WOW-0500').first()).toBeVisible()
  })
}

// ---------------------------------------------------------------------------
// 5.2: Service worker registration in production build
// ---------------------------------------------------------------------------

test.describe('Service Worker', () => {
  test('main entry point is loaded as module script', async ({ page }) => {
    await page.goto('/')

    const mainContent = await page.evaluate(() => {
      const scripts = Array.from(document.querySelectorAll('script[type="module"]'))
      // Vite may add a cache-busting query string after a hot update.
      return scripts.map(s => s.getAttribute('src')?.split('?')[0])
    })
    expect(mainContent).toContain('/src/main.tsx')
  })

  test('main.tsx source contains SW registration code', async ({ page }) => {
    const response = await page.goto('/src/main.tsx')
    const text = await response!.text()
    expect(text).toContain('serviceWorker')
    expect(text).toContain('/sw.js')
  })
})

// ---------------------------------------------------------------------------
// 5.3: Offline fallback page
// ---------------------------------------------------------------------------

test.describe('Offline Fallback', () => {
  test('offline.html is accessible and contains expected content', async ({ page }) => {
    const response = await page.goto('/offline.html')
    expect(response).not.toBeNull()
    expect(response!.status()).toBe(200)

    await expect(page.locator('body')).toContainText("You're Offline")
    const retryButton = page.getByRole('button', { name: /retry|try again/i })
    await expect(retryButton).toBeVisible()
  })

  test('offline.html has retry functionality', async ({ page }) => {
    await page.goto('/offline.html')

    const retryButton = page.getByRole('button', { name: /retry|try again/i })
    await expect(retryButton).toBeVisible()
  })
})

// ---------------------------------------------------------------------------
// 5.4: InstallPrompt renders after 2s delay
// ---------------------------------------------------------------------------

async function sendInstallPrompt(page: Page) {
  // Network idle can precede React mounting Layout. Only start measuring the
  // prompt delay after its listener has acknowledged the cancelable event.
  await expect.poll(() => page.evaluate(() => {
    const event = Object.assign(new Event('beforeinstallprompt', { cancelable: true }), {
      prompt: () => Promise.resolve(),
      userChoice: Promise.resolve({ outcome: 'dismissed' }),
    })
    window.dispatchEvent(event)
    return event.defaultPrevented
  })).toBe(true)
}

test.describe('InstallPrompt Component', () => {
  test('shows install prompt on beforeinstallprompt event', async ({ page }) => {
    const errors = collectErrors(page)

    await page.addInitScript(() => {
      localStorage.removeItem('pwa-install-dismissed')
    })

    await page.goto('/')
    await page.waitForLoadState('networkidle')

    await sendInstallPrompt(page)

    const prompt = page.locator('text=Install app')
    await expect(prompt).toBeVisible({ timeout: 5000 })

    expect(errors).toHaveLength(0)
  })

  test('shows iOS instructions for iOS user agents', async ({ page, context }) => {
    await context.addInitScript(() => {
      localStorage.removeItem('pwa-install-dismissed')
    })

    const iosPage = await context.newPage()
    await iosPage.addInitScript(() => {
      Object.defineProperty(navigator, 'userAgent', {
        get: () => 'Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) AppleWebKit/605.1.15',
      })
      localStorage.removeItem('pwa-install-dismissed')
    })
    await iosPage.goto('/')
    await iosPage.waitForLoadState('networkidle')

    const iosPrompt = iosPage.locator('text=Add to Home')
    await expect(iosPrompt).toBeVisible({ timeout: 5000 })

    await iosPage.close()
  })

  // ---------------------------------------------------------------------------
  // 5.5: Dismissal persists in localStorage
  // ---------------------------------------------------------------------------

  test('dismissal stores timestamp in localStorage', async ({ page }) => {
    await page.addInitScript(() => {
      localStorage.removeItem('pwa-install-dismissed')
    })

    await page.goto('/')
    await page.waitForLoadState('networkidle')

    await sendInstallPrompt(page)

    const prompt = page.locator('text=Install app')
    await expect(prompt).toBeVisible({ timeout: 5000 })

    const dismissButton = page.getByRole('button', { name: 'Dismiss install prompt' })
    await dismissButton.click()

    await expect(prompt).not.toBeVisible()

    const dismissed = await page.evaluate(() => localStorage.getItem('pwa-install-dismissed'))
    expect(dismissed).not.toBeNull()
    const parsed = new Date(dismissed!)
    expect(parsed.getTime()).toBeGreaterThan(0)
  })

  test('dismissed prompt does not reappear within 7 days', async ({ page }) => {
    const recentDismissal = new Date().toISOString()

    await page.addInitScript((dismissalDate: string) => {
      localStorage.setItem('pwa-install-dismissed', dismissalDate)
    }, recentDismissal)

    await page.goto('/')
    await page.waitForLoadState('networkidle')

    await sendInstallPrompt(page)

    await page.waitForTimeout(3000)

    const prompt = page.locator('text=Install app')
    await expect(prompt).not.toBeVisible()
  })

  test('dismissed prompt reappears after 7 days', async ({ page }) => {
    const oldDismissal = new Date(Date.now() - 8 * 24 * 60 * 60 * 1000).toISOString()

    await page.addInitScript((dismissalDate: string) => {
      localStorage.setItem('pwa-install-dismissed', dismissalDate)
    }, oldDismissal)

    await page.goto('/')
    await page.waitForLoadState('networkidle')

    await sendInstallPrompt(page)
    expect(await page.evaluate(() => localStorage.getItem('pwa-install-dismissed'))).toBeNull()

    const prompt = page.locator('text=Install app')
    await expect(prompt).toBeVisible({ timeout: 5000 })
  })
})

// ---------------------------------------------------------------------------
// 5.6: PWA meta tags in index.html
// ---------------------------------------------------------------------------

test.describe('PWA Meta Tags', () => {
  test('theme-color meta tag is present', async ({ page }) => {
    await page.goto('/')
    const themeColor = await page.locator('meta[name="theme-color"]').getAttribute('content')
    expect(themeColor).toBe('#d4a017')
  })

  test('apple-mobile-web-app-capable is present', async ({ page }) => {
    await page.goto('/')
    const capable = await page.locator('meta[name="apple-mobile-web-app-capable"]').getAttribute('content')
    expect(capable).toBe('yes')
  })

  test('apple-mobile-web-app-status-bar-style is present', async ({ page }) => {
    await page.goto('/')
    const style = await page.locator('meta[name="apple-mobile-web-app-status-bar-style"]').getAttribute('content')
    expect(style).toBe('black-translucent')
  })

  test('apple-touch-icon points to PNG', async ({ page }) => {
    await page.goto('/')
    const href = await page.locator('link[rel="apple-touch-icon"]').getAttribute('href')
    expect(href).toBe('/apple-touch-icon.png')
  })

  test('manifest link is present', async ({ page }) => {
    await page.goto('/')
    const href = await page.locator('link[rel="manifest"]').getAttribute('href')
    expect(href).toBe('/manifest.json')
  })

  test('mobile-web-app-capable is present', async ({ page }) => {
    await page.goto('/')
    const capable = await page.locator('meta[name="mobile-web-app-capable"]').getAttribute('content')
    expect(capable).toBe('yes')
  })

  test('application-name is set', async ({ page }) => {
    await page.goto('/')
    const name = await page.locator('meta[name="application-name"]').getAttribute('content')
    expect(name).toBe('Infinity Boost')
  })
})
