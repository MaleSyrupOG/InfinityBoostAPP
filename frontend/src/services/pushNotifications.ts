/**
 * Push Notification Service
 *
 * Handles browser push notification subscription and permission management.
 */

import { api } from './api'

const VAPID_PUBLIC_KEY = import.meta.env.VITE_VAPID_PUBLIC_KEY || ''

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
      console.log('Notification permission denied')
      return false
    }

    // Get service worker registration
    const registration = await navigator.serviceWorker.ready

    // Check for existing subscription
    let subscription = await registration.pushManager.getSubscription()

    if (!subscription) {
      // Get VAPID key from API if not in env
      let vapidKey = VAPID_PUBLIC_KEY
      if (!vapidKey) {
        try {
          const response = await api.get('/push/vapid-public-key')
          vapidKey = response.data.publicKey
        } catch (e) {
          console.error('Failed to get VAPID key:', e)
          return false
        }
      }

      // Subscribe to push
      subscription = await registration.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: urlBase64ToUint8Array(vapidKey)
      })
    }

    // Send subscription to backend
    const subscriptionJson = subscription.toJSON()
    await api.post('/push/subscribe', {
      endpoint: subscriptionJson.endpoint,
      p256dh_key: subscriptionJson.keys?.p256dh,
      auth_key: subscriptionJson.keys?.auth,
      user_agent: navigator.userAgent,
      device_name: getDeviceName()
    })

    console.log('Successfully subscribed to push notifications')
    return true

  } catch (error) {
    console.error('Failed to subscribe to push:', error)
    return false
  }
}

/**
 * Unsubscribe from push notifications
 */
export async function unsubscribeFromPush(): Promise<boolean> {
  if (!isPushSupported()) {
    return false
  }

  try {
    const registration = await navigator.serviceWorker.ready
    const subscription = await registration.pushManager.getSubscription()

    if (subscription) {
      // Unsubscribe from browser
      await subscription.unsubscribe()

      // Notify backend
      await api.delete('/push/unsubscribe', {
        params: { endpoint: subscription.endpoint }
      })
    }

    console.log('Successfully unsubscribed from push notifications')
    return true

  } catch (error) {
    console.error('Failed to unsubscribe from push:', error)
    return false
  }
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

  } catch (error) {
    console.error('Failed to check subscription status:', error)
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

/**
 * Show a test notification (for debugging)
 */
export async function showTestNotification(): Promise<void> {
  if (!isPushSupported() || getPermissionStatus() !== 'granted') {
    console.warn('Cannot show test notification - not permitted')
    return
  }

  const registration = await navigator.serviceWorker.ready
  await registration.showNotification('Test Notification', {
    body: 'Push notifications are working!',
    icon: '/icons/icon.svg',
    badge: '/icons/icon.svg',
    tag: 'test-notification',
    data: { url: '/' }
  })
}
