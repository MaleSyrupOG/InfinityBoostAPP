import { toast } from 'sonner'
import { ROUTES } from '../constants/routes'
import { buildOAuthState } from './security'

const DISCORD_CLIENT_ID = import.meta.env.VITE_DISCORD_CLIENT_ID || ''
const localDemo = import.meta.env.VITE_LOCAL_DEMO === 'true'
const isLoginConfigured = localDemo || Boolean(DISCORD_CLIENT_ID)
if (!isLoginConfigured && !import.meta.env.DEV) {
  // Fail loud in browser console rather than silently sending an empty
  // client_id to Discord (which produced "invalid OAuth2 redirect" 400s).
  // eslint-disable-next-line no-console
  console.error(
    '[config] VITE_DISCORD_CLIENT_ID is not set: nobody can sign in. ' +
    'Set it in the build env to enable Discord OAuth.'
  )
}
const getDiscordRedirectUri = () => {
  if (import.meta.env.VITE_DISCORD_REDIRECT_URI) {
    return import.meta.env.VITE_DISCORD_REDIRECT_URI
  }
  return `${window.location.origin}/auth/callback`
}

/** The one way into the app: every login button calls this, with the page that they come back to. Without one they go to My Orders. */
export async function loginAndGoTo(page?: string): Promise<void> {
  if (localDemo) {
    window.location.assign(page ? `/local/?to=${encodeURIComponent(page)}` : '/local/')
    return
  }
  if (!isLoginConfigured) {
    toast.error('Sign in is not set up here yet. Tell an admin.')
    return
  }
  try {
    const state = await buildOAuthState(page ?? ROUTES.dashboard)
    const params = new URLSearchParams({
      client_id: DISCORD_CLIENT_ID,
      redirect_uri: getDiscordRedirectUri(),
      response_type: 'code',
      scope: 'identify',
      state,
    })
    window.location.href = `https://discord.com/api/oauth2/authorize?${params}`
  } catch {
    toast.error('We could not take you to Discord to sign in. Please try again.')
  }
}
