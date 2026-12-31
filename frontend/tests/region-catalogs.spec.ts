import { test, expect, type Page, type ConsoleMessage, type Route } from '@playwright/test'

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

const MOCK_ADMIN_USER = {
  id: '00000000-0000-0000-0000-000000000099',
  discord_id: '999999999',
  discord_username: 'TestAdmin',
  role: 'admin',
  roles: ['customer', 'admin'],
  is_owner: true,
  has_seen_walkthrough: true,
  is_guild_member: true,
  avatar_url: null,
  created_at: '2026-01-01T00:00:00',
}

const MOCK_SERVICES = [
  {
    id: '00000000-0000-0000-0000-000000000010',
    name: 'Mythic+10 Carry',
    category: 'MYTHIC_PLUS',
    description: 'Full M+10 carry.',
    plain_description: null,
    price_eu: 50000,
    price_us: 45000,
    price_kr: 0,
    price_tw: 0,
    is_active: true,
    image_url: null,
    sort_order: 1,
    default_boosters_required: 1,
    game_id: null,
    estimated_minutes: 60,
    options: [],
    game: null,
  },
  {
    id: '00000000-0000-0000-0000-000000000011',
    name: 'Raid Carry Normal',
    category: 'RAID',
    description: 'Normal raid carry.',
    plain_description: null,
    price_eu: 80000,
    price_us: 72000,
    price_kr: 60000,
    price_tw: 55000,
    is_active: true,
    image_url: null,
    sort_order: 2,
    default_boosters_required: 1,
    game_id: null,
    estimated_minutes: 120,
    options: [],
    game: null,
  },
]

async function mockApis(page: Page) {
  const handler = async (route: Route) => {
    const url = route.request().url()

    if (url.includes('/auth/me')) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(MOCK_ADMIN_USER),
      })
      return
    }

    if (url.includes('/games')) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify([{ id: 'wow', name: 'World of Warcraft', subtitle: 'The War Within', is_active: true, image_url: null }]),
      })
      return
    }

    if (url.includes('/services/categories')) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify([]),
      })
      return
    }

    if (url.includes('/marketing/flash-sales')) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ flash_sales: [] }),
      })
      return
    }

    if (url.includes('/marketing/bundles/all')) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ bundles: [] }),
      })
      return
    }

    if (url.includes('/marketing/bundles')) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ bundles: [] }),
      })
      return
    }

    if (url.includes('/services') && !url.includes('/service/')) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(MOCK_SERVICES),
      })
      return
    }

    if (url.includes('/service/') || (url.includes('/services/') && url.match(/\/services\/[0-9a-f-]+/))) {
      const service = MOCK_SERVICES[0]
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(service),
      })
      return
    }

    await route.fallback()
  }

  await page.route(
    (url) => url.origin === 'http://localhost:8000' || url.pathname.startsWith('/api/'),
    handler,
  )
}


// ---------------------------------------------------------------------------
// Region Selector Tests
// ---------------------------------------------------------------------------

test.describe('Region-Specific Service Catalogs', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/')
    await mockApis(page)
  })

  test('region selector renders all 4 regions on Services page', async ({ page }) => {
    const errors = collectErrors(page)
    await page.goto('/services?game=wow')
    await page.waitForLoadState('networkidle')

    // Should show all 4 region buttons
    await expect(page.getByRole('button', { name: 'EU' })).toBeVisible()
    await expect(page.getByRole('button', { name: 'US' })).toBeVisible()
    await expect(page.getByRole('button', { name: 'KR' })).toBeVisible()
    await expect(page.getByRole('button', { name: 'TW' })).toBeVisible()
    expect(errors).toEqual([])
  })

  test('switching region updates displayed prices', async ({ page }) => {
    await page.goto('/services?game=wow')
    await page.waitForLoadState('networkidle')

    // Default is EU — Raid Carry should show 80,000g
    await expect(page.getByText('80,000g')).toBeVisible()

    // Switch to US — Raid Carry should show 72,000g
    await page.getByRole('button', { name: 'US' }).click()
    await expect(page.getByText('72,000g')).toBeVisible()
  })

  test('region persists via URL param', async ({ page }) => {
    // Navigate directly with ?region=us
    await page.goto('/services?game=wow&region=us')
    await page.waitForLoadState('networkidle')

    // US should be the active region
    const usButton = page.getByRole('button', { name: 'US' })
    await expect(usButton).toHaveAttribute('aria-pressed', 'true')
  })

  test('services with price=0 in selected region are filtered out', async ({ page }) => {
    // Mythic+10 has price_kr=0, price_tw=0
    // Switch to KR — only Raid Carry should appear
    await page.goto('/services?game=wow&region=kr')
    await page.waitForLoadState('networkidle')

    // Raid Carry should be visible (price_kr=60000)
    await expect(page.getByText('Raid Carry Normal')).toBeVisible()

    // Mythic+10 should NOT be visible (price_kr=0)
    await expect(page.getByText('Mythic+10 Carry')).not.toBeVisible()
  })

})

test('admin service cards show multi-region prices', async ({ page }) => {
  // Auth must be registered before route mocks and navigation
  await page.addInitScript(() => {
    localStorage.setItem('token', 'fake-admin-jwt-token')
  })

  const handler = async (route: Route) => {
    const url = route.request().url()

    if (url.includes('/auth/me')) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(MOCK_ADMIN_USER),
      })
      return
    }

    if (url.includes('/games')) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify([]),
      })
      return
    }

    if (url.includes('/services/categories')) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify([]),
      })
      return
    }

    if (url.includes('/marketing/')) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ bundles: [], flash_sales: [] }),
      })
      return
    }

    if (url.includes('/services')) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(MOCK_SERVICES),
      })
      return
    }

    await route.fallback()
  }

  await page.route(
    (url) => url.origin === 'http://localhost:8000' || url.pathname.startsWith('/api/'),
    handler,
  )

  await page.goto('/admin/catalog/services')
  await page.waitForLoadState('networkidle')

  // Service with EU + US prices should show both
  await expect(page.getByText('Mythic+10 Carry')).toBeVisible({ timeout: 10000 })
  await expect(page.getByText(/EU: 50,000g/)).toBeVisible()
  await expect(page.getByText(/US: 45,000g/)).toBeVisible()
})
