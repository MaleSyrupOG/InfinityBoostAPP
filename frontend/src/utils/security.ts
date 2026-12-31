/** The sign-ins that this browser asked for and that have not come back, with the page that each one goes to. It is for all of its tabs: on a
 *  phone, the app of Discord comes back in another one. */
const SIGN_INS_KEY = 'oauth_sign_ins'
/** As long as the API waits for one (generate_oauth_state in backend/app/routers/auth.py). */
const SIGN_IN_MS = 10 * 60 * 1000

interface SignIn { state: string; to: string; at: number; draft?: string }

/** What somebody has written in a Custom Order before they sign in. Only their tab has it, until they are back. A sign-in takes it to the tab
 *  that it comes back in. */
export const DRAFT = 'custom_order_draft'

function signIns(): SignIn[] {
  try {
    const saved = JSON.parse(localStorage.getItem(SIGN_INS_KEY) ?? '[]') as SignIn[]
    return saved.filter(({ at }) => Date.now() - at < SIGN_IN_MS)
  } catch {
    return []
  }
}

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
  const { state } = response.data
  localStorage.setItem(SIGN_INS_KEY, JSON.stringify([...signIns(), { state, to: returnUrl, at: Date.now(), draft: sessionStorage.getItem(DRAFT) ?? undefined }]))
  return state
}

/**
 * The page that a sign-in goes to, or null if this browser did not ask for it. Each one is for one time.
 */
export function finishSignIn(state: string | null): string | null {
  const asked = signIns()
  const mine = asked.find((one) => one.state === state)
  const left = asked.filter((one) => one !== mine)
  if (left.length) localStorage.setItem(SIGN_INS_KEY, JSON.stringify(left))
  else localStorage.removeItem(SIGN_INS_KEY)
  if (mine?.draft) sessionStorage.setItem(DRAFT, mine.draft)
  return mine ? sanitizeReturnUrl(mine.to) : null
}
