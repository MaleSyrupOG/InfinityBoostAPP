import { useEffect, useState, useRef } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { useAuth } from '../context/AuthContext'
import { authApi, marketingApi } from '../services/api'
import { getStoredReferralCode, clearStoredReferralCode } from '../hooks/useReferral'
import { apiReason } from '../utils/apiError'
import { finishSignIn } from '../utils/security'
import InfinityLoader from '../components/InfinityLoader'
import LoginButton from '../components/LoginButton'
import ServerFirst from '../components/ServerFirst'
import { ROUTES } from '../constants'

const FRAME = 'mx-auto max-w-xl px-4 py-24 text-center'

interface Failure {
  says: string
  /** The page that they were on their way to. Without it, trying again does not help. */
  back?: string
}

function AuthCallback() {
  const [searchParams] = useSearchParams()
  const navigate = useNavigate()
  const { login } = useAuth()
  const [failure, setFailure] = useState<Failure | null>(null)
  // Not in the Discord server: the page that they go on to once they are
  const [outside, setOutside] = useState<string | null>(null)
  const [isNotOurs, setIsNotOurs] = useState(false)
  const hasRun = useRef(false)

  useEffect(() => {
    // Prevent double execution in React Strict Mode
    if (hasRun.current) return
    hasRun.current = true

    const code = searchParams.get('code')
    const errorParam = searchParams.get('error')
    const stateParam = searchParams.get('state')
    const returnUrl = finishSignIn(stateParam)

    if (errorParam || !code) {
      setFailure({
        says: errorParam ? 'You did not sign in with Discord, or it failed there.' : 'Discord did not say who you are. Please try again.',
        back: returnUrl ?? ROUTES.dashboard,
      })
      return
    }

    // Only the sign-in that somebody began in this browser goes on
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
          setOutside(returnUrl)
        } else {
          // A 403 says why they cannot come in, as a ban. In any other case what helps is to try again, and a 503 says when
          const status = err?.response?.status
          const reason = [403, 503].includes(status) ? apiReason(err, '') : ''
          setFailure({
            says: reason || 'Something went wrong on the way back from Discord. Please try again.', back: status === 403 && reason ? undefined : returnUrl,
          })
        }
      })
  }, [searchParams, login, navigate])

  if (outside) return <div className={FRAME}><ServerFirst back={outside} /></div>

  if (isNotOurs) {
    return (
      <div className={FRAME} role="alert">
        <h1 className="text-3xl sm:text-4xl font-bold">This Sign-In Cannot Go On</h1>
        <p className="mt-4 mb-8 text-gray-400 text-balance">
          It did not start in this browser, or it was used already. Nothing has changed here. Start again to sign in with your account.
        </p>
        <LoginButton />
      </div>
    )
  }

  if (failure) {
    return (
      <div className={FRAME} role="alert">
        <h1 className="text-3xl sm:text-4xl font-bold">Sign-In Failed</h1>
        <p className="mt-4 text-gray-400 text-balance">{failure.says}</p>
        <div className="mt-8 flex flex-col-reverse sm:flex-row sm:justify-center gap-3">
          <Link to={ROUTES.home} className={failure.back ? 'btn-secondary' : 'btn-primary'}>Back to Home</Link>
          {failure.back && <LoginButton back={failure.back} />}
        </div>
      </div>
    )
  }

  return (
    <div className={`${FRAME} flex flex-col items-center gap-4`}>
      <InfinityLoader size="lg" color="gold" />
      <p className="text-gray-400">Signing you in...</p>
    </div>
  )
}

export default AuthCallback
