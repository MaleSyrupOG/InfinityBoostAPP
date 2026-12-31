const OAUTH_NONCE_KEY = 'oauth_nonce'
const OAUTH_RETURN_URL_KEY = 'oauth_return_url'

/**
 * Validates a return URL to prevent open-redirect attacks: only a page of this website, read as the browser would read it.
 * Returns `/dashboard` for any other. The page of profiles of the local demo does the same (local/profiles.html).
 */
export function sanitizeReturnUrl(raw: string | null): string {
  const fallback = '/dashboard'
  if (!raw?.startsWith('/')) return fallback

  try {
    // A browser takes `/\evil.com`, or `/` and `/` with a tab between them, for `//evil.com`, which is another website
    const { origin, pathname, search, hash } = new URL(raw, window.location.origin)
    // `/.//evil.com` is of this website, and what is left of it is not
    return origin === window.location.origin && !pathname.startsWith('//') ? pathname + search + hash : fallback
  } catch {
    return fallback
  }
}

/**
 * Builds the OAuth state parameter for Discord login.
 * Fetches a server-side CSRF nonce from POST /auth/oauth-state.
 * Throws on failure — callers must handle the error and show a user message.
 */
export async function buildOAuthState(returnUrl: string): Promise<string> {
  if (import.meta.env.VITE_LOCAL_DEMO === 'true') {
    window.location.assign('/local/')
    throw new Error('Discord is disabled in the local environment')
  }
  const { authApi } = await import('../services/api/auth')
  const response = await authApi.generateOAuthState()
  const nonce = response.data.state
  sessionStorage.setItem(OAUTH_NONCE_KEY, nonce)
  sessionStorage.setItem(OAUTH_RETURN_URL_KEY, returnUrl)
  return nonce
}

/**
 * Validates the OAuth state (nonce) returned by Discord and retrieves
 * the stored return URL from sessionStorage.
 * Returns the sanitized return URL on success, or `/dashboard` on any failure.
 * Always cleans up stored values after validation.
 */
export function validateOAuthState(state: string | null): string {
  const fallback = '/dashboard'

  const storedNonce = sessionStorage.getItem(OAUTH_NONCE_KEY)
  const storedReturnUrl = sessionStorage.getItem(OAUTH_RETURN_URL_KEY)
  sessionStorage.removeItem(OAUTH_NONCE_KEY)
  sessionStorage.removeItem(OAUTH_RETURN_URL_KEY)

  if (!state || !storedNonce) return fallback

  if (state !== storedNonce) return fallback

  return sanitizeReturnUrl(storedReturnUrl)
}
