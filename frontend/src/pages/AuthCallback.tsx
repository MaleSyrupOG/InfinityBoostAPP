import { useEffect, useState, useRef } from 'react'
import { useNavigate, useSearchParams } from 'react-router'
import { useAuth } from '../context/AuthContext'
import { authApi, marketingApi } from '../services/api'
import { getStoredReferralCode, clearStoredReferralCode } from '../hooks/useReferral'
import { apiReason } from '../utils/apiError'
import { finishSignIn } from '../utils/security'
import LoginButton from '../components/LoginButton'
import { DISCORD_INVITE_URL } from '../constants'

function AuthCallback() {
  const [searchParams] = useSearchParams()
  const navigate = useNavigate()
  const { login } = useAuth()
  const [error, setError] = useState<string | null>(null)
  const [requiresDiscord, setRequiresDiscord] = useState(false)
  const [isNotOurs, setIsNotOurs] = useState(false)
  const hasRun = useRef(false)

  useEffect(() => {
    // Prevent double execution in React Strict Mode
    if (hasRun.current) return
    hasRun.current = true

    const code = searchParams.get('code')
    const errorParam = searchParams.get('error')

    if (errorParam) {
      setError('Discord authentication was cancelled or failed.')
      return
    }

    if (!code) {
      setError('No authorization code received from Discord.')
      return
    }

    // Only the sign-in that somebody began in this browser goes on
    const stateParam = searchParams.get('state')
    const returnUrl = finishSignIn(stateParam)
    if (returnUrl === null) {
      setIsNotOurs(true)
      return
    }

    // Exchange code for token — pass state for server-side CSRF validation
    const redirectUri = `${window.location.origin}/auth/callback`
    authApi
      .discordCallback(code, redirectUri, stateParam || undefined)
      .then(async (response) => {
        const { access_token, refresh_token, user } = response.data
        login(access_token, user, refresh_token)

        // Track referral if there's a stored code
        const referralCode = getStoredReferralCode()
        if (referralCode) {
          try {
            await marketingApi.trackReferral(referralCode, window.location.href)
          } catch {
            // Silently fail - user might already be referred or code invalid
          } finally {
            clearStoredReferralCode()
          }
        }

        // Redirect to the original page or dashboard
        navigate(returnUrl)
      })
      .catch((err) => {
        console.error('Auth error:', err)
        // Check if this is a Discord membership required error
        if (apiReason(err, '') === 'DISCORD_MEMBERSHIP_REQUIRED') {
          setRequiresDiscord(true)
        } else {
          // A 403 says why they cannot come in, as a ban. In any other case what helps is to try again
          const failed = 'Failed to authenticate with Discord. Please try again.'
          setError(err?.response?.status === 403 ? apiReason(err, failed) : failed)
        }
      })
  }, [searchParams, login, navigate])

  // Discord membership required screen
  if (requiresDiscord) {
    return (
      <div className="min-h-screen flex items-center justify-center px-4">
        <div className="max-w-2xl mx-auto text-center">
          <div className="bg-wow-card border border-yellow-500/30 rounded-lg p-8">
            <div className="text-6xl mb-6">🔒</div>
            <h1 className="text-2xl font-bold text-wow-gold mb-4">
              Discord Membership Required
            </h1>
            <p className="text-gray-400 mb-6">
              To use Infinity Boost services, you must be a member of our Discord server.
              Join our community to access all features and place orders.
            </p>
            <div className="space-y-4">
              <a
                href={DISCORD_INVITE_URL}
                target="_blank"
                rel="noopener noreferrer"
                className="btn-primary inline-flex items-center gap-2"
              >
                <svg className="w-5 h-5" viewBox="0 0 24 24" fill="currentColor">
                  <path d="M20.317 4.37a19.791 19.791 0 0 0-4.885-1.515.074.074 0 0 0-.079.037c-.21.375-.444.864-.608 1.25a18.27 18.27 0 0 0-5.487 0 12.64 12.64 0 0 0-.617-1.25.077.077 0 0 0-.079-.037A19.736 19.736 0 0 0 3.677 4.37a.07.07 0 0 0-.032.027C.533 9.046-.32 13.58.099 18.057a.082.082 0 0 0 .031.057 19.9 19.9 0 0 0 5.993 3.03.078.078 0 0 0 .084-.028c.462-.63.874-1.295 1.226-1.994a.076.076 0 0 0-.041-.106 13.107 13.107 0 0 1-1.872-.892.077.077 0 0 1-.008-.128 10.2 10.2 0 0 0 .372-.292.074.074 0 0 1 .077-.01c3.928 1.793 8.18 1.793 12.062 0a.074.074 0 0 1 .078.01c.12.098.246.198.373.292a.077.077 0 0 1-.006.127 12.299 12.299 0 0 1-1.873.892.077.077 0 0 0-.041.107c.36.698.772 1.362 1.225 1.993a.076.076 0 0 0 .084.028 19.839 19.839 0 0 0 6.002-3.03.077.077 0 0 0 .032-.054c.5-5.177-.838-9.674-3.549-13.66a.061.061 0 0 0-.031-.03z" />
                </svg>
                Join Our Discord
              </a>
              <p className="text-sm text-gray-500">
                After joining, click below to try logging in again.
              </p>
              <button
                onClick={() => navigate('/')}
                className="text-sm text-gray-400 hover:text-white transition-colors"
              >
                Return Home
              </button>
            </div>
          </div>
        </div>
      </div>
    )
  }

  if (isNotOurs) {
    return (
      <div className="min-h-screen flex items-center justify-center px-4">
        <div className="card max-w-md text-center" role="alert">
          <h1 className="text-2xl font-bold mb-2">This Sign-In Cannot Go On</h1>
          <p className="text-gray-400 mb-6">
            It did not start in this browser, or it was used already. Nothing has changed here. Start again to sign in with your account.
          </p>
          <LoginButton />
        </div>
      </div>
    )
  }

  if (error) {
    return (
      <div className="min-h-screen flex items-center justify-center">
        <div className="card max-w-md text-center">
          <div className="text-6xl mb-4">❌</div>
          <h1 className="text-2xl font-bold mb-2">Authentication Failed</h1>
          <p className="text-gray-400 mb-6">{error}</p>
          <button onClick={() => navigate('/')} className="btn-primary">
            Return Home
          </button>
        </div>
      </div>
    )
  }

  return (
    <div className="min-h-screen flex items-center justify-center">
      <div className="card max-w-md text-center">
        <div className="text-6xl mb-4 animate-pulse">🔐</div>
        <h1 className="text-2xl font-bold mb-2">Authenticating...</h1>
        <p className="text-gray-400">Please wait while we verify your Discord account.</p>
      </div>
    </div>
  )
}

export default AuthCallback
