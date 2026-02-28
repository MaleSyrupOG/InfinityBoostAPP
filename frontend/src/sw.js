import { precacheAndRoute, cleanupOutdatedCaches, createHandlerBoundToURL, matchPrecache } from 'workbox-precaching'
import { clientsClaim } from 'workbox-core'
import { registerRoute, NavigationRoute, setCatchHandler } from 'workbox-routing'

// Take control immediately for auto-update behavior
self.skipWaiting()
clientsClaim()

// Precache built assets (manifest injected by VitePWA at build time)
precacheAndRoute(self.__WB_MANIFEST)
cleanupOutdatedCaches()

// SPA navigation: serve the precached app shell for all navigation requests.
// The denylist excludes API paths so they always go to the network.
const navigationHandler = createHandlerBoundToURL('/index.html')
registerRoute(new NavigationRoute(navigationHandler, {
  denylist: [/^\/api\//],
}))

// Offline fallback: if the app shell is somehow not in precache (e.g., first
// visit while offline), serve the static offline page instead.
setCatchHandler(async ({ event }) => {
  if (event.request.mode === 'navigate') {
    const offlineResponse = await matchPrecache('/offline.html')
    return offlineResponse || Response.error()
  }
  return Response.error()
})

// ---------------------------------------------------------------------------
// Push notification handlers
// ---------------------------------------------------------------------------

self.addEventListener('push', (event) => {
  if (!event.data) return

  let data
  try {
    data = event.data.json()
  } catch (e) {
    console.error('[SW] Failed to parse push data:', e)
    data = { title: 'Infinity Boost', body: event.data.text() }
  }

  const options = {
    body: data.body || '',
    icon: data.icon || '/icons/icon.svg',
    badge: data.badge || '/icons/icon.svg',
    vibrate: [100, 50, 100],
    tag: data.tag || 'infinity-boost-notification',
    renotify: true,
    requireInteraction: data.requireInteraction || false,
    timestamp: data.timestamp ? new Date(data.timestamp).getTime() : Date.now(),
    data: {
      url: data.url || '/',
      type: data.data?.type || 'general',
      ...data.data
    },
    actions: data.actions || []
  }

  event.waitUntil(
    self.registration.showNotification(data.title || 'Infinity Boost', options)
  )
})

self.addEventListener('notificationclick', (event) => {
  event.notification.close()

  const urlToOpen = event.notification.data?.url || '/'

  event.waitUntil(
    self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then((windowClients) => {
      for (const client of windowClients) {
        const clientUrl = new URL(client.url)
        if (clientUrl.origin === self.location.origin && 'focus' in client) {
          client.navigate(urlToOpen)
          return client.focus()
        }
      }
      if (self.clients.openWindow) {
        return self.clients.openWindow(urlToOpen)
      }
    })
  )
})

self.addEventListener('notificationclose', () => {
  // Notification dismissed — no action needed
})
