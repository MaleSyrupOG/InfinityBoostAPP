/**
 * Push Notification Service
 *
 * Handles browser push notification subscription and permission management.
 */

import { api } from './api'

let vapidKey: string | null | undefined = import.meta.env.VITE_VAPID_PUBLIC_KEY || undefined

/** What a browser subscribes with: the key of the build, or the one that the API gives. Null in an installation that has none, where nobody gets
 *  them. It is asked for once while the page is open. */
async function publicKey(): Promise<string | null> {
  if (vapidKey === undefined) vapidKey = (await api.get<{ publicKey: string | null }>('/push/vapid-public-key')).data.publicKey
  return vapidKey
}

/** An API that does not answer says nothing of its keys. */
const canBeSent = (): Promise<boolean> => publicKey().then((key) => key !== null, () => true)

/**
 * Check if push notifications are supported
 */
export function isPushSupported(): boolean {
  return 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window
}

/**
 * Get current notification permission status
 */
export function getPermissionStatus(): NotificationPermission {
  if (!('Notification' in window)) {
    return 'denied'
  }
  return Notification.permission
}

/**
 * Request notification permission from user
 */
export async function requestPermission(): Promise<NotificationPermission> {
  if (!('Notification' in window)) {
    console.warn('Notifications not supported')
    return 'denied'
  }

  const permission = await Notification.requestPermission()
  return permission
}

/**
 * Convert a base64 string to Uint8Array (for VAPID key)
 */
function urlBase64ToUint8Array(base64String: string): Uint8Array<ArrayBuffer> {
  const padding = '='.repeat((4 - (base64String.length % 4)) % 4)
  const base64 = (base64String + padding).replace(/-/g, '+').replace(/_/g, '/')

  const rawData = window.atob(base64)
  const outputArray = new Uint8Array(rawData.length)

  for (let i = 0; i < rawData.length; ++i) {
    outputArray[i] = rawData.charCodeAt(i)
  }
  return outputArray
}

/** The address of this browser that our API did not take. The browser says that they are on, and nobody sends it any. It is known until the page is
 *  closed: each one that opens gives it again (NotificationPrompt). */
let notTaken: string | null = null

/**
 * Subscribe to push notifications
 */
export async function subscribeToPush(): Promise<boolean> {
  if (!isPushSupported()) {
    console.warn('Push notifications not supported')
    return false
  }

  try {
    // Request permission first
    const permission = await requestPermission()
    if (permission !== 'granted') {
      return false
    }

    // Get service worker registration
    const registration = await navigator.serviceWorker.ready

    // Check for existing subscription
    const existing = await registration.pushManager.getSubscription()
    const subscription = existing ?? await registration.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey: urlBase64ToUint8Array(await publicKey() ?? '')
    })

    // Send subscription to backend
    const subscriptionJson = subscription.toJSON()
    try {
      await api.post('/push/subscribe', {
        endpoint: subscriptionJson.endpoint,
        p256dh_key: subscriptionJson.keys?.p256dh,
        auth_key: subscriptionJson.keys?.auth,
        device_name: getDeviceName()
      })
      notTaken = null
    } catch {
      notTaken = subscription.endpoint
      if (!existing) await subscription.unsubscribe()
      return false
    }

    return true

  } catch {
    return false
  }
}

/** The subscription of this browser, if it has one. `ready` never comes in a browser without the worker, and signing out does not wait. */
export async function currentSubscription(): Promise<PushSubscription | null> {
  if (!isPushSupported() || getPermissionStatus() !== 'granted') return null
  try {
    const registration = await navigator.serviceWorker.getRegistration()
    return await registration?.pushManager.getSubscription() ?? null
  } catch {
    return null
  }
}

/** If this browser shows the notifications of the website. `not on yet`: it would, but our API does not know it. Null where it cannot, also without the
 *  worker that gets them or the keys that send them: they are not offered there. */
export async function notificationsHere(): Promise<'on' | 'not on yet' | 'off' | 'blocked' | null> {
  if (!isPushSupported() || !(await navigator.serviceWorker.getRegistration())) return null
  const subscription = await currentSubscription()
  if (subscription) return subscription.endpoint === notTaken ? 'not on yet' : 'on'
  if (!(await canBeSent())) return null
  return getPermissionStatus() === 'denied' ? 'blocked' : 'off'
}

/** False if the browser did not do it, and then nothing changed. */
export async function unsubscribeFromPush(): Promise<boolean> {
  const subscription = await currentSubscription()
  if (subscription && !(await subscription.unsubscribe().catch(() => false))) return false
  // They are off already. Without this the API would know it when the next one does not arrive
  if (subscription) void forget(subscription.endpoint).catch(() => {})
  return true
}

async function forget(endpoint: string) {
  const { data } = await api.get<{ id: string; endpoint: string }[]>('/push/subscriptions')
  const one = data.find((browser) => browser.endpoint === endpoint)
  if (one) await api.delete(`/push/subscriptions/${one.id}`)
}

/**
 * Check if currently subscribed to push notifications
 */
export async function isSubscribed(): Promise<boolean> {
  if (!isPushSupported()) {
    return false
  }

  try {
    const registration = await navigator.serviceWorker.ready
    const subscription = await registration.pushManager.getSubscription()
    return subscription !== null

  } catch {
    return false
  }
}

/**
 * Get a friendly device name
 */
function getDeviceName(): string {
  const ua = navigator.userAgent

  if (/iPhone/.test(ua)) return 'iPhone'
  if (/iPad/.test(ua)) return 'iPad'
  if (/Android/.test(ua)) {
    if (/Mobile/.test(ua)) return 'Android Phone'
    return 'Android Tablet'
  }
  if (/Windows/.test(ua)) return 'Windows PC'
  if (/Mac/.test(ua)) return 'Mac'
  if (/Linux/.test(ua)) return 'Linux'

  return 'Unknown Device'
}
