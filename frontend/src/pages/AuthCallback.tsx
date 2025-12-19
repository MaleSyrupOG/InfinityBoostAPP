import { useEffect, useState, useRef } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import { authApi } from '../services/api'

function AuthCallback() {
  const [searchParams] = useSearchParams()
  const navigate = useNavigate()
  const { login } = useAuth()
  const [error, setError] = useState<string | null>(null)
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

    // Get the return URL from state parameter (defaults to dashboard)
    const returnUrl = searchParams.get('state') || '/dashboard'

    // Exchange code for token
    const redirectUri = `${window.location.origin}/auth/callback`
    authApi
      .discordCallback(code, redirectUri)
      .then((response) => {
        const { access_token, user } = response.data
        login(access_token, user)
        // Redirect to the original page or dashboard
        navigate(returnUrl)
      })
      .catch((err) => {
        console.error('Auth error:', err)
        setError('Failed to authenticate with Discord. Please try again.')
      })
  }, [searchParams, login, navigate])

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
