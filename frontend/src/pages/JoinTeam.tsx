import { useState, useEffect } from 'react'
import { Link } from 'react-router'
import { useMutation, useQuery } from '@tanstack/react-query'
import type { AxiosError } from 'axios'
import { toast } from 'sonner'
import { useAuth } from '../context/AuthContext'
import { boosterApplicationsApi, CreateBoosterApplication } from '../services/api'
import { hasRole } from '../services/api/auth'
import { SEO } from '../components/SEO'
import InfinityLoader from '../components/InfinityLoader'
import { buildOAuthState } from '../utils/security'
import { DISCORD_INVITE_URL } from '../constants'

const DISCORD_CLIENT_ID = import.meta.env.VITE_DISCORD_CLIENT_ID || ''
const getDiscordRedirectUri = () => {
  if (import.meta.env.VITE_DISCORD_REDIRECT_URI) {
    return import.meta.env.VITE_DISCORD_REDIRECT_URI
  }
  return `${window.location.origin}/auth/callback`
}

type RoleSelection = 'booster' | 'advertiser' | 'both' | null

const specialtyOptions = [
  { value: 'mythic_plus', label: 'Mythic+ Dungeons' },
  { value: 'raid', label: 'Raid Boosts' },
  { value: 'pvp', label: 'PvP Services' },
  { value: 'leveling', label: 'Leveling' },
  { value: 'achievement', label: 'Achievements' },
]

const regionOptions = [
  { value: 'EU', label: 'Europe (EU)' },
  { value: 'US', label: 'Americas (US)' },
  { value: 'KR', label: 'Korea (KR)' },
  { value: 'TW', label: 'Taiwan (TW)' },
]

const paymentOptions = [
  { value: 'trade', label: 'Direct Trade' },
  { value: 'mail', label: 'In-game Mail' },
  { value: 'auction', label: 'Auction House' },
]

function JoinTeam() {
  const { user, isAuthenticated } = useAuth()
  const [submitted, setSubmitted] = useState(false)
  const [selectedRole, setSelectedRole] = useState<RoleSelection>(null)
  const [formData, setFormData] = useState<CreateBoosterApplication>({
    discord_id: '',
    discord_username: '',
    character_name: '',
    character_realm: '',
    region: 'EU',
    experience_description: '',
    specialties: [],
    hours_per_week: 10,
    raiderio_url: '',
    warcraftlogs_url: '',
    payment_preference: 'trade',
  })

  // Pre-fill Discord info if logged in
  useEffect(() => {
    if (user) {
      setFormData(prev => ({
        ...prev,
        discord_id: user.discord_id,
        discord_username: user.discord_username,
      }))
    }
  }, [user])

  // Check if user already applied (for any role - the backend will tell us if they can reapply)
  const { data: statusCheck, isLoading: isCheckingStatus } = useQuery({
    queryKey: ['application-status', formData.discord_id],
    queryFn: () => boosterApplicationsApi.checkStatus(formData.discord_id),
    enabled: !!formData.discord_id && !!user?.is_guild_member,
  })

  const submitMutation = useMutation({
    mutationFn: (data: CreateBoosterApplication) => boosterApplicationsApi.submit(data),
    onSuccess: () => {
      setSubmitted(true)
    },
  })

  // A text, or a list with one reason for each field with a wrong value.
  const refusal = (submitMutation.error as AxiosError<{ detail?: string | { msg: string }[] }> | null)?.response?.data?.detail
  const reason = Array.isArray(refusal)
    ? refusal.map(({ msg }) => msg.replace(/^Value error, /, '')).join('. ')
    : refusal

  const handleSpecialtyChange = (specialty: string) => {
    setFormData(prev => ({
      ...prev,
      specialties: prev.specialties.includes(specialty)
        ? prev.specialties.filter(s => s !== specialty)
        : [...prev.specialties, specialty],
    }))
  }

  const handleLogin = async () => {
    try {
      const state = await buildOAuthState('/join-team')
      const params = new URLSearchParams({
        client_id: DISCORD_CLIENT_ID,
        redirect_uri: getDiscordRedirectUri(),
        response_type: 'code',
        scope: 'identify',
        state,
      })
      window.location.href = `https://discord.com/api/oauth2/authorize?${params}`
    } catch {
      toast.error('Unable to connect to authentication service. Please try again.')
    }
  }

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()

    if (formData.specialties.length === 0) {
      toast.error('Please select at least one specialty')
      return
    }
    if (formData.experience_description.length < 20) {
      toast.error('Please provide more details about your experience')
      return
    }

    submitMutation.mutate(formData)
  }

  // Already a booster - show message
  if (isAuthenticated && user && (hasRole(user, 'booster') || hasRole(user, 'admin'))) {
    return (
      <div className="py-12 sm:py-20">
        <div className="container mx-auto px-4 max-w-2xl text-center">
          <div className="card p-8">
            <div className="text-6xl mb-6">🎉</div>
            <h1 className="text-2xl sm:text-3xl font-bold text-wow-gold mb-4">
              You're Already a Booster!
            </h1>
            <div className="flex items-center justify-center gap-3 mb-6">
              {user.discord_avatar && (
                <img src={user.discord_avatar} alt="" className="w-16 h-16 rounded-full ring-2 ring-green-500/50" />
              )}
              <div className="text-left">
                <p className="text-white font-medium text-lg">{user.discord_username}</p>
                <p className="text-green-400 text-sm flex items-center gap-1">
                  <span>✓</span> {hasRole(user, 'admin') ? 'Admin' : 'Verified Booster'}
                </p>
              </div>
            </div>
            <p className="text-gray-300 mb-6">
              You already have the Booster role and can start taking orders right away!
            </p>
            <div className="flex flex-col sm:flex-row gap-4 justify-center">
              <a href="/booster" className="btn-primary">
                Go to Booster Dashboard
              </a>
              <a href="/services" className="btn-secondary">
                View Available Services
              </a>
            </div>
          </div>
        </div>
      </div>
    )
  }

  // Loading state while checking application status (only show for booster/both roles)
  if ((selectedRole === 'booster' || selectedRole === 'both') && isAuthenticated && user?.is_guild_member && isCheckingStatus) {
    return (
      <div className="py-12 sm:py-20">
        <div className="container mx-auto px-4 max-w-2xl text-center">
          <div className="card p-8">
            <div className="flex flex-col items-center gap-4">
              <InfinityLoader size="lg" color="gold" />
              <p className="text-gray-400">Checking application status...</p>
            </div>
          </div>
        </div>
      </div>
    )
  }

  // Already applied - show status (but allow reapply if rejected and not yet a booster)
  // Only show for booster/both role selection
  if ((selectedRole === 'booster' || selectedRole === 'both') && statusCheck?.data?.has_applied && !statusCheck?.data?.can_reapply) {
    const statusColors: Record<string, string> = {
      pending: 'text-yellow-400',
      reviewing: 'text-blue-400',
      approved: 'text-green-400',
      rejected: 'text-red-400',
    }
    const status = statusCheck.data.status || 'pending'

    return (
      <div className="py-12 sm:py-20">
        <div className="container mx-auto px-4 max-w-2xl text-center">
          <div className="card p-8">
            <h1 className="text-2xl sm:text-3xl font-bold text-wow-gold mb-4">
              Application Submitted
            </h1>
            <p className="text-gray-300 mb-6">
              You have already submitted an application.
            </p>
            <div className="bg-wow-dark/50 rounded-lg p-4 mb-6">
              <p className="text-gray-400 mb-2">Current Status:</p>
              <p className={`text-xl font-bold capitalize ${statusColors[status]}`}>
                {status}
              </p>
              {statusCheck.data.applied_at && (
                <p className="text-gray-500 text-sm mt-2">
                  Applied on {new Date(statusCheck.data.applied_at).toLocaleDateString('en-US')}
                </p>
              )}
            </div>
            {status === 'pending' && (
              <p className="text-gray-400">
                Our team is reviewing your application. You'll receive a Discord DM when there's an update.
              </p>
            )}
            {status === 'reviewing' && (
              <p className="text-blue-400">
                Your application is being reviewed by our team. Hang tight!
              </p>
            )}
            {status === 'approved' && (
              <p className="text-green-400">
                Congratulations! Check your Discord DMs for next steps.
              </p>
            )}
            {status === 'rejected' && (
              <p className="text-gray-400">
                Unfortunately, your application was not approved at this time.
              </p>
            )}
          </div>
        </div>
      </div>
    )
  }

  // Success state
  if (submitted) {
    return (
      <div className="py-12 sm:py-20">
        <div className="container mx-auto px-4 max-w-2xl text-center">
          <div className="card p-8">
            <div className="text-6xl mb-6">🎉</div>
            <h1 className="text-2xl sm:text-3xl font-bold text-wow-gold mb-4">
              Application Submitted!
            </h1>
            <p className="text-gray-300 mb-6">
              Thank you for applying to join our boosting team!
            </p>
            <div className="bg-wow-dark/50 rounded-lg p-4 text-left mb-6">
              <h3 className="font-semibold text-wow-gold mb-2">What happens next?</h3>
              <ul className="text-gray-400 space-y-2">
                <li>1. Our team will review your application</li>
                <li>2. You'll receive a Discord DM with the result</li>
                <li>3. If approved, you'll get the Booster role and a welcome guide</li>
              </ul>
            </div>

            {/* Prompt to also apply as advertiser if they chose both */}
            {selectedRole === 'both' && (
              <div className="bg-purple-500/10 border border-purple-500/30 rounded-lg p-4 text-left">
                <h3 className="font-semibold text-purple-400 mb-2 flex items-center gap-2">
                  <span>📣</span> Also interested in advertising?
                </h3>
                <p className="text-gray-400 text-sm mb-4">
                  You selected both roles! While waiting for your booster application,
                  you can also apply to become an advertiser.
                </p>
                <Link to="/become-advertiser" className="btn-secondary text-sm inline-flex items-center gap-2">
                  Apply as Advertiser
                  <span>→</span>
                </Link>
              </div>
            )}
          </div>
        </div>
      </div>
    )
  }

  return (
    <>
      <SEO
        title="Join Our Team | Become a WoW Booster or Advertiser - Earn Gold"
        description="Join Infinity Boost as a booster or advertiser and earn gold. Apply now to become part of our professional team. Boosters complete orders, advertisers find customers."
        keywords="become WoW booster, join boosting team, earn WoW gold, booster application, WoW carry job, professional booster, M+ booster recruitment, advertiser job, WoW gold earning"
      />
      <div className="py-8 sm:py-12">
        <div className="container mx-auto px-4 max-w-4xl">
          {/* Hero Section */}
        <div className="text-center mb-8 sm:mb-12">
          <h1 className="text-3xl sm:text-4xl lg:text-5xl font-bold text-wow-gold mb-4">
            Join Our Team
          </h1>
          <p className="text-gray-300 text-lg max-w-2xl mx-auto">
            Earn gold with Infinity Boost. Choose your path - become a booster, advertiser, or both!
          </p>
        </div>

        {/* Role Selection - Show if no role selected yet */}
        {!selectedRole && (
          <div className="mb-8 sm:mb-12">
            <h2 className="text-xl font-bold text-center mb-6">How would you like to earn?</h2>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              {/* Booster Card */}
              <button
                onClick={() => setSelectedRole('booster')}
                className="card p-6 text-left border border-wow-gold/30 hover:border-wow-gold transition-all hover:-translate-y-1 group"
              >
                <div className="text-4xl mb-3">⚔️</div>
                <h3 className="text-xl font-bold text-wow-gold mb-2 group-hover:text-white transition-colors">Booster</h3>
                <p className="text-gray-400 text-sm mb-4">
                  Complete M+, raids, PvP, and other content for customers.
                </p>
                <ul className="text-gray-500 text-xs space-y-1">
                  <li>• High skill required</li>
                  <li>• Professional environment</li>
                  <li>• Pick orders you like</li>
                </ul>
              </button>

              {/* Advertiser Card */}
              <button
                onClick={() => setSelectedRole('advertiser')}
                className="card p-6 text-left border border-purple-500/30 hover:border-purple-500 transition-all hover:-translate-y-1 group"
              >
                <div className="text-4xl mb-3">📣</div>
                <h3 className="text-xl font-bold text-purple-400 mb-2 group-hover:text-white transition-colors">Advertiser</h3>
                <p className="text-gray-400 text-sm mb-4">
                  Find customers in Trade chat, Discord, forums - no boosting needed.
                </p>
                <ul className="text-gray-500 text-xs space-y-1">
                  <li>• No skill required</li>
                  <li>• Competitive commission</li>
                  <li>• Work from anywhere</li>
                </ul>
              </button>

              {/* Both Card */}
              <button
                onClick={() => setSelectedRole('both')}
                className="card p-6 text-left border border-green-500/30 hover:border-green-500 transition-all hover:-translate-y-1 group bg-gradient-to-br from-green-500/5 to-transparent"
              >
                <div className="text-4xl mb-3">🌟</div>
                <h3 className="text-xl font-bold text-green-400 mb-2 group-hover:text-white transition-colors">Both Roles</h3>
                <p className="text-gray-400 text-sm mb-4">
                  Maximize earnings - boost orders AND find customers.
                </p>
                <ul className="text-gray-500 text-xs space-y-1">
                  <li>• Double income streams</li>
                  <li>• Top earner potential</li>
                  <li>• Most flexibility</li>
                </ul>
              </button>
            </div>
          </div>
        )}

        {/* Role Selected - Show back button */}
        {selectedRole && (
          <div className="mb-6">
            <button
              onClick={() => setSelectedRole(null)}
              className="text-gray-400 hover:text-white flex items-center gap-2 text-sm"
            >
              <span>←</span> Choose a different role
            </button>
          </div>
        )}

        {/* Advertiser Selected - Redirect to Advertiser Page */}
        {selectedRole === 'advertiser' && (
          <div className="card p-8 text-center">
            <div className="text-5xl mb-4">📣</div>
            <h2 className="text-2xl font-bold text-purple-400 mb-4">Become an Advertiser</h2>
            <p className="text-gray-400 mb-6 max-w-lg mx-auto">
              Great choice! As an advertiser, you'll earn gold commissions by finding customers
              for our boosting services. No gaming skill required - just be social!
            </p>
            <Link to="/become-advertiser" className="btn-primary inline-flex items-center gap-2 px-8 py-3">
              Continue to Advertiser Application
              <span>→</span>
            </Link>
          </div>
        )}

        {/* Both Selected - Show info and booster form first */}
        {selectedRole === 'both' && !submitted && (
          <div className="bg-green-500/10 border border-green-500/30 rounded-lg p-4 mb-6">
            <p className="text-green-400 text-sm">
              <strong>Applying for both roles:</strong> Complete the booster application below first.
              After approval, you can also apply as an advertiser to maximize your earnings!
            </p>
          </div>
        )}

        {/* Benefits - Show for booster or both */}
        {(selectedRole === 'booster' || selectedRole === 'both') && !submitted && (
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 mb-8 sm:mb-12">
            <div className="card p-4 text-center">
              <div className="text-3xl mb-2">💰</div>
              <h3 className="font-semibold text-wow-gold">Competitive Commission</h3>
              <p className="text-gray-400 text-sm">Earn gold for every order you complete</p>
            </div>
            <div className="card p-4 text-center">
              <div className="text-3xl mb-2">🕐</div>
              <h3 className="font-semibold text-wow-gold">Flexible Hours</h3>
              <p className="text-gray-400 text-sm">Work when you want, pick orders you like</p>
            </div>
            <div className="card p-4 text-center">
              <div className="text-3xl mb-2">🏆</div>
              <h3 className="font-semibold text-wow-gold">Grow Your Rep</h3>
              <p className="text-gray-400 text-sm">Build ratings and become a top booster</p>
            </div>
          </div>
        )}

        {/* Steps Progress - Show for booster or both */}
        {(selectedRole === 'booster' || selectedRole === 'both') && (
        <div className="flex items-center justify-center gap-2 sm:gap-4 mb-8">
          <div className={`flex items-center gap-2 ${isAuthenticated ? 'text-green-400' : 'text-wow-gold'}`}>
            <div className={`w-8 h-8 rounded-full flex items-center justify-center text-sm font-bold ${
              isAuthenticated ? 'bg-green-500/20 border-2 border-green-500' : 'bg-wow-gold/20 border-2 border-wow-gold'
            }`}>
              {isAuthenticated ? '✓' : '1'}
            </div>
            <span className="hidden sm:inline text-sm">Join Discord</span>
          </div>
          <div className="w-8 sm:w-16 h-0.5 bg-gray-700" />
          <div className={`flex items-center gap-2 ${isAuthenticated && user?.is_guild_member ? 'text-green-400' : isAuthenticated ? 'text-wow-gold' : 'text-gray-500'}`}>
            <div className={`w-8 h-8 rounded-full flex items-center justify-center text-sm font-bold ${
              isAuthenticated && user?.is_guild_member ? 'bg-green-500/20 border-2 border-green-500' :
              isAuthenticated ? 'bg-wow-gold/20 border-2 border-wow-gold' : 'bg-gray-700 border-2 border-gray-600'
            }`}>
              {isAuthenticated && user?.is_guild_member ? '✓' : '2'}
            </div>
            <span className="hidden sm:inline text-sm">Login</span>
          </div>
          <div className="w-8 sm:w-16 h-0.5 bg-gray-700" />
          <div className={`flex items-center gap-2 ${isAuthenticated && user?.is_guild_member ? 'text-wow-gold' : 'text-gray-500'}`}>
            <div className={`w-8 h-8 rounded-full flex items-center justify-center text-sm font-bold ${
              isAuthenticated && user?.is_guild_member ? 'bg-wow-gold/20 border-2 border-wow-gold' : 'bg-gray-700 border-2 border-gray-600'
            }`}>
              3
            </div>
            <span className="hidden sm:inline text-sm">Apply</span>
          </div>
        </div>
        )}

        {/* Step 1: Not logged in - Show for booster or both */}
        {(selectedRole === 'booster' || selectedRole === 'both') && !isAuthenticated && (
          <div className="card p-6 sm:p-8 text-center">
            <div className="text-5xl mb-4">👋</div>
            <h2 className="text-xl sm:text-2xl font-bold text-wow-gold mb-4">
              Step 1: Join Our Discord & Login
            </h2>
            <p className="text-gray-400 mb-6 max-w-lg mx-auto">
              To apply as a booster, you first need to be a member of our Discord community.
              Join our server and then login with Discord to continue your application.
            </p>
            <div className="flex flex-col sm:flex-row gap-4 justify-center">
              <a
                href={DISCORD_INVITE_URL}
                target="_blank"
                rel="noopener noreferrer"
                className="btn-secondary inline-flex items-center justify-center gap-2"
              >
                <svg className="w-5 h-5" viewBox="0 0 24 24" fill="currentColor">
                  <path d="M20.317 4.37a19.791 19.791 0 0 0-4.885-1.515.074.074 0 0 0-.079.037c-.21.375-.444.864-.608 1.25a18.27 18.27 0 0 0-5.487 0 12.64 12.64 0 0 0-.617-1.25.077.077 0 0 0-.079-.037A19.736 19.736 0 0 0 3.677 4.37a.07.07 0 0 0-.032.027C.533 9.046-.32 13.58.099 18.057a.082.082 0 0 0 .031.057 19.9 19.9 0 0 0 5.993 3.03.078.078 0 0 0 .084-.028c.462-.63.874-1.295 1.226-1.994a.076.076 0 0 0-.041-.106 13.107 13.107 0 0 1-1.872-.892.077.077 0 0 1-.008-.128 10.2 10.2 0 0 0 .372-.292.074.074 0 0 1 .077-.01c3.928 1.793 8.18 1.793 12.062 0a.074.074 0 0 1 .078.01c.12.098.246.198.373.292a.077.077 0 0 1-.006.127 12.299 12.299 0 0 1-1.873.892.077.077 0 0 0-.041.107c.36.698.772 1.362 1.225 1.993a.076.076 0 0 0 .084.028 19.839 19.839 0 0 0 6.002-3.03.077.077 0 0 0 .032-.054c.5-5.177-.838-9.674-3.549-13.66a.061.061 0 0 0-.031-.03z" />
                </svg>
                Join Discord Server
              </a>
              <button
                onClick={handleLogin}
                className="btn-primary inline-flex items-center justify-center gap-2"
              >
                <svg className="w-5 h-5" viewBox="0 0 24 24" fill="currentColor">
                  <path d="M20.317 4.37a19.791 19.791 0 0 0-4.885-1.515.074.074 0 0 0-.079.037c-.21.375-.444.864-.608 1.25a18.27 18.27 0 0 0-5.487 0 12.64 12.64 0 0 0-.617-1.25.077.077 0 0 0-.079-.037A19.736 19.736 0 0 0 3.677 4.37a.07.07 0 0 0-.032.027C.533 9.046-.32 13.58.099 18.057a.082.082 0 0 0 .031.057 19.9 19.9 0 0 0 5.993 3.03.078.078 0 0 0 .084-.028c.462-.63.874-1.295 1.226-1.994a.076.076 0 0 0-.041-.106 13.107 13.107 0 0 1-1.872-.892.077.077 0 0 1-.008-.128 10.2 10.2 0 0 0 .372-.292.074.074 0 0 1 .077-.01c3.928 1.793 8.18 1.793 12.062 0a.074.074 0 0 1 .078.01c.12.098.246.198.373.292a.077.077 0 0 1-.006.127 12.299 12.299 0 0 1-1.873.892.077.077 0 0 0-.041.107c.36.698.772 1.362 1.225 1.993a.076.076 0 0 0 .084.028 19.839 19.839 0 0 0 6.002-3.03.077.077 0 0 0 .032-.054c.5-5.177-.838-9.674-3.549-13.66a.061.061 0 0 0-.031-.03z" />
                </svg>
                Login with Discord
              </button>
            </div>
            <p className="text-gray-500 text-sm mt-4">
              Already a member? Just click "Login with Discord" above.
            </p>
          </div>
        )}

        {/* Step 2: Logged in but not guild member - Show for booster or both */}
        {(selectedRole === 'booster' || selectedRole === 'both') && isAuthenticated && !user?.is_guild_member && (
          <div className="card p-6 sm:p-8 text-center">
            <div className="text-5xl mb-4">🔗</div>
            <h2 className="text-xl sm:text-2xl font-bold text-wow-gold mb-4">
              Step 2: Join Our Discord Server
            </h2>
            <div className="flex items-center justify-center gap-3 mb-6">
              {user?.discord_avatar && (
                <img src={user.discord_avatar} alt="" className="w-12 h-12 rounded-full ring-2 ring-wow-gold/50" />
              )}
              <div className="text-left">
                <p className="text-white font-medium">{user?.discord_username}</p>
                <p className="text-gray-400 text-sm">Logged in</p>
              </div>
            </div>
            <p className="text-gray-400 mb-6 max-w-lg mx-auto">
              Great! You're logged in. Now join our Discord server to become part of the community
              and unlock access to the booster application.
            </p>
            <a
              href={DISCORD_INVITE_URL}
              target="_blank"
              rel="noopener noreferrer"
              className="btn-primary inline-flex items-center justify-center gap-2"
            >
              <svg className="w-5 h-5" viewBox="0 0 24 24" fill="currentColor">
                <path d="M20.317 4.37a19.791 19.791 0 0 0-4.885-1.515.074.074 0 0 0-.079.037c-.21.375-.444.864-.608 1.25a18.27 18.27 0 0 0-5.487 0 12.64 12.64 0 0 0-.617-1.25.077.077 0 0 0-.079-.037A19.736 19.736 0 0 0 3.677 4.37a.07.07 0 0 0-.032.027C.533 9.046-.32 13.58.099 18.057a.082.082 0 0 0 .031.057 19.9 19.9 0 0 0 5.993 3.03.078.078 0 0 0 .084-.028c.462-.63.874-1.295 1.226-1.994a.076.076 0 0 0-.041-.106 13.107 13.107 0 0 1-1.872-.892.077.077 0 0 1-.008-.128 10.2 10.2 0 0 0 .372-.292.074.074 0 0 1 .077-.01c3.928 1.793 8.18 1.793 12.062 0a.074.074 0 0 1 .078.01c.12.098.246.198.373.292a.077.077 0 0 1-.006.127 12.299 12.299 0 0 1-1.873.892.077.077 0 0 0-.041.107c.36.698.772 1.362 1.225 1.993a.076.076 0 0 0 .084.028 19.839 19.839 0 0 0 6.002-3.03.077.077 0 0 0 .032-.054c.5-5.177-.838-9.674-3.549-13.66a.061.061 0 0 0-.031-.03z" />
              </svg>
              Join Discord Server
            </a>
            <p className="text-gray-500 text-sm mt-4">
              After joining, refresh this page to continue your application.
            </p>
          </div>
        )}

        {/* Step 3: Application Form (logged in + guild member) - Show for booster or both */}
        {(selectedRole === 'booster' || selectedRole === 'both') && isAuthenticated && user?.is_guild_member && (
          <div className="card p-6 sm:p-8">
            {/* Logged in user info */}
            <div className="flex items-center gap-4 mb-6 p-4 bg-green-500/10 border border-green-500/30 rounded-lg">
              {user?.discord_avatar && (
                <img src={user.discord_avatar} alt="" className="w-12 h-12 rounded-full ring-2 ring-green-500/50" />
              )}
              <div>
                <p className="text-green-400 font-medium flex items-center gap-2">
                  <span>✓</span> Applying as {user?.discord_username}
                </p>
                <p className="text-gray-400 text-sm">Discord member verified</p>
              </div>
            </div>

            <h2 className="text-xl sm:text-2xl font-bold text-wow-gold mb-6">
              Booster Application
            </h2>

            <form onSubmit={handleSubmit} className="space-y-6">
              {/* Character Info */}
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                <div>
                  <label className="block text-gray-300 mb-2">Main Character *</label>
                  <input
                    type="text"
                    value={formData.character_name}
                    onChange={e => setFormData({ ...formData, character_name: e.target.value })}
                    className="input w-full"
                    placeholder="Character name"
                    required
                  />
                </div>
                <div>
                  <label className="block text-gray-300 mb-2">Realm *</label>
                  <input
                    type="text"
                    value={formData.character_realm}
                    onChange={e => setFormData({ ...formData, character_realm: e.target.value })}
                    className="input w-full"
                    placeholder="e.g., Illidan"
                    required
                  />
                </div>
                <div>
                  <label className="block text-gray-300 mb-2">Region *</label>
                  <select
                    value={formData.region}
                    onChange={e => setFormData({ ...formData, region: e.target.value })}
                    className="input w-full"
                    required
                  >
                    {regionOptions.map(opt => (
                      <option key={opt.value} value={opt.value}>{opt.label}</option>
                    ))}
                  </select>
                </div>
              </div>

              {/* Specialties */}
              <div>
                <label className="block text-gray-300 mb-2">Specialties * (select all that apply)</label>
                <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3">
                  {specialtyOptions.map(opt => (
                    <label
                      key={opt.value}
                      className={`flex items-center justify-center p-3 rounded-lg cursor-pointer border transition-colors ${
                        formData.specialties.includes(opt.value)
                          ? 'border-wow-gold bg-wow-gold/20 text-wow-gold'
                          : 'border-gray-700 bg-wow-dark hover:border-gray-600'
                      }`}
                    >
                      <input
                        type="checkbox"
                        checked={formData.specialties.includes(opt.value)}
                        onChange={() => handleSpecialtyChange(opt.value)}
                        className="sr-only"
                      />
                      <span className="text-sm text-center">{opt.label}</span>
                    </label>
                  ))}
                </div>
              </div>

              {/* Experience */}
              <div>
                <label className="block text-gray-300 mb-2">Tell us about your boosting experience *</label>
                <textarea
                  value={formData.experience_description}
                  onChange={e => setFormData({ ...formData, experience_description: e.target.value })}
                  className="input w-full min-h-[120px]"
                  placeholder="Describe your experience with WoW boosting, your achievements, highest keys completed, raid progress, PvP ratings, etc."
                  required
                />
                <p className="text-gray-500 text-xs mt-1">Minimum 20 characters</p>
              </div>

              {/* Hours per week */}
              <div>
                <label className="block text-gray-300 mb-2">Hours available per week *</label>
                <input
                  type="number"
                  value={formData.hours_per_week}
                  onChange={e => setFormData({ ...formData, hours_per_week: parseInt(e.target.value) || 0 })}
                  className="input w-32"
                  min="1"
                  max="168"
                  required
                />
                <p className="text-gray-500 text-xs mt-1">Approximate hours you can dedicate to boosting</p>
              </div>

              {/* Profile Links */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label className="block text-gray-300 mb-2">Raider.io Profile (optional)</label>
                  <input
                    type="url"
                    value={formData.raiderio_url}
                    onChange={e => setFormData({ ...formData, raiderio_url: e.target.value })}
                    className="input w-full"
                    placeholder="https://raider.io/characters/..."
                  />
                </div>
                <div>
                  <label className="block text-gray-300 mb-2">Warcraftlogs Profile (optional)</label>
                  <input
                    type="url"
                    value={formData.warcraftlogs_url}
                    onChange={e => setFormData({ ...formData, warcraftlogs_url: e.target.value })}
                    className="input w-full"
                    placeholder="https://www.warcraftlogs.com/character/..."
                  />
                </div>
              </div>

              {/* Payment Preference */}
              <div>
                <label className="block text-gray-300 mb-2">Preferred Payment Method *</label>
                <select
                  value={formData.payment_preference}
                  onChange={e => setFormData({ ...formData, payment_preference: e.target.value as 'trade' | 'mail' | 'auction' })}
                  className="input w-full sm:w-auto"
                  required
                >
                  {paymentOptions.map(opt => (
                    <option key={opt.value} value={opt.value}>{opt.label}</option>
                  ))}
                </select>
                <p className="text-gray-500 text-xs mt-1">How you prefer to receive your gold earnings</p>
              </div>

              {/* Submit */}
              <div className="pt-4">
                <button
                  type="submit"
                  disabled={submitMutation.isPending}
                  className="btn-primary w-full sm:w-auto px-8 py-3 text-lg disabled:opacity-50"
                >
                  {submitMutation.isPending ? 'Submitting...' : 'Submit Application'}
                </button>
                {submitMutation.isError && (
                  <p className="text-red-400 mt-2">
                    {reason || 'Failed to submit application. Please try again.'}
                  </p>
                )}
              </div>
            </form>
          </div>
        )}
        </div>
      </div>
    </>
  )
}

export default JoinTeam
