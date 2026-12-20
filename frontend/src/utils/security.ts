const OAUTH_NONCE_KEY = 'oauth_nonce'
const OAUTH_RETURN_URL_KEY = 'oauth_return_url'

/**
 * Validates a return URL to prevent open-redirect attacks.
 * Only allows relative paths starting with `/` that do not escape to an external origin.
 * Returns `/dashboard` for any invalid input.
 */
export function sanitizeReturnUrl(raw: string | null): string {
  const fallback = '/dashboard'
  if (!raw) return fallback

  // Must start with exactly one `/` (not `//` which browsers treat as protocol-relative)
  if (!raw.startsWith('/') || raw.startsWith('//')) return fallback

  // Must not contain a colon (blocks `javascript:`, `data:`, and scheme-based redirects)
  if (raw.includes(':')) return fallback

  return raw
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
