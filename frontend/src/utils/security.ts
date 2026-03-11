const OAUTH_NONCE_KEY = 'oauth_nonce'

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
 * Generates a cryptographic nonce, stores it in sessionStorage, and returns it.
 * Used as the CSRF token for the Discord OAuth state parameter.
 */
export function generateOAuthNonce(): string {
  const nonce = crypto.randomUUID()
  sessionStorage.setItem(OAUTH_NONCE_KEY, nonce)
  return nonce
}

/**
 * Encodes a return URL and nonce into the OAuth `state` parameter.
 * Format: `<returnUrl>|<nonce>`
 */
export function buildOAuthState(returnUrl: string): string {
  const nonce = generateOAuthNonce()
  return `${returnUrl}|${nonce}`
}

/**
 * Parses the OAuth state parameter and validates the nonce against sessionStorage.
 * Returns the sanitized return URL on success, or `/dashboard` on any failure.
 * Always cleans up the stored nonce after validation.
 */
export function validateOAuthState(state: string | null): string {
  const fallback = '/dashboard'
  if (!state) return fallback

  const storedNonce = sessionStorage.getItem(OAUTH_NONCE_KEY)
  sessionStorage.removeItem(OAUTH_NONCE_KEY)

  if (!storedNonce) return fallback

  const pipeIndex = state.lastIndexOf('|')
  if (pipeIndex === -1) return fallback

  const returnUrl = state.substring(0, pipeIndex)
  const nonce = state.substring(pipeIndex + 1)

  if (nonce !== storedNonce) return fallback

  return sanitizeReturnUrl(returnUrl)
}
