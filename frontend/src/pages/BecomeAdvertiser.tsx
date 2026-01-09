import { useState, useEffect } from 'react'
import { useAuth } from '../context/AuthContext'
import { SEO } from '../components/SEO'

const DISCORD_CLIENT_ID = import.meta.env.VITE_DISCORD_CLIENT_ID || ''
const getDiscordRedirectUri = () => {
  if (import.meta.env.VITE_DISCORD_REDIRECT_URI) {
    return import.meta.env.VITE_DISCORD_REDIRECT_URI
  }
  return `${window.location.origin}/auth/callback`
}

const regionOptions = [
  { value: 'EU', label: 'Europe (EU)' },
  { value: 'US', label: 'Americas (US)' },
  { value: 'KR', label: 'Korea (KR)' },
  { value: 'TW', label: 'Taiwan (TW)' },
]

const experienceLevels = [
  { value: 'none', label: 'No prior experience' },
  { value: 'some', label: 'Some experience (1-6 months)' },
  { value: 'experienced', label: 'Experienced (6+ months)' },
  { value: 'veteran', label: 'Veteran advertiser (2+ years)' },
]

const availabilityOptions = [
  { value: '5-10', label: '5-10 hours/week' },
  { value: '10-20', label: '10-20 hours/week' },
  { value: '20-30', label: '20-30 hours/week' },
  { value: '30+', label: '30+ hours/week' },
]

function BecomeAdvertiser() {
  const { user, isAuthenticated } = useAuth()
  const [submitted, setSubmitted] = useState(false)
  const [formData, setFormData] = useState({
    discord_id: '',
    discord_username: '',
    character_name: '',
    character_realm: '',
    region: 'EU',
    experience_level: 'none',
    previous_communities: '',
    availability: '10-20',
    languages: '',
    why_join: '',
  })

  useEffect(() => {
    if (user) {
      setFormData(prev => ({
        ...prev,
        discord_id: user.discord_id,
        discord_username: user.discord_username,
      }))
    }
  }, [user])

  const handleLogin = () => {
    const params = new URLSearchParams({
      client_id: DISCORD_CLIENT_ID,
      redirect_uri: getDiscordRedirectUri(),
      response_type: 'code',
      scope: 'identify email',
      state: '/become-advertiser',
    })
    window.location.href = `https://discord.com/api/oauth2/authorize?${params}`
  }

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    // For now, open Discord ticket - can be replaced with API call later
    window.open('https://discord.gg/infinityboost', '_blank')
    setSubmitted(true)
  }

  // Already an advertiser
  if (user?.role === 'advertiser' || user?.role === 'admin') {
    return (
      <>
        <SEO
          title="Become an Advertiser | Infinity Boost"
          description="Join Infinity Boost as an advertiser and earn gold commissions by bringing in customers. Flexible hours, great earnings."
          keywords="WoW advertiser job, become advertiser, WoW boost sales, earn gold advertising, boost community job"
        />
        <div className="py-12">
          <div className="container mx-auto px-4 text-center">
            <div className="text-6xl mb-4">🎉</div>
            <h1 className="text-3xl font-bold mb-4 text-wow-gold">You're Already Part of the Team!</h1>
            <p className="text-gray-400 mb-6">
              You're already registered as an {user.role}. Head to your dashboard to get started.
            </p>
            <a href="/advertiser" className="btn-primary px-8 py-3">
              Go to Dashboard
            </a>
          </div>
        </div>
      </>
    )
  }

  // Submission success
  if (submitted) {
    return (
      <>
        <SEO
          title="Application Submitted | Infinity Boost"
          description="Your advertiser application has been submitted. Join our Discord to complete the process."
          keywords="WoW advertiser application, boost community"
        />
        <div className="py-12">
          <div className="container mx-auto px-4 text-center max-w-2xl">
            <div className="text-6xl mb-4">✅</div>
            <h1 className="text-3xl font-bold mb-4 text-wow-gold">Application Started!</h1>
            <p className="text-gray-400 mb-6">
              Join our Discord server and open a ticket in the #become-advertiser channel to complete your application.
              Our team will review your application and get back to you within 24-48 hours.
            </p>
            <div className="card p-6 mb-6">
              <h2 className="text-xl font-bold mb-4">Next Steps:</h2>
              <ol className="text-left text-gray-300 space-y-3">
                <li className="flex items-start gap-3">
                  <span className="bg-wow-gold text-black rounded-full w-6 h-6 flex items-center justify-center text-sm font-bold shrink-0">1</span>
                  <span>Join our Discord server if you haven't already</span>
                </li>
                <li className="flex items-start gap-3">
                  <span className="bg-wow-gold text-black rounded-full w-6 h-6 flex items-center justify-center text-sm font-bold shrink-0">2</span>
                  <span>Go to the #become-advertiser channel</span>
                </li>
                <li className="flex items-start gap-3">
                  <span className="bg-wow-gold text-black rounded-full w-6 h-6 flex items-center justify-center text-sm font-bold shrink-0">3</span>
                  <span>Open a ticket and mention your Discord: <strong className="text-wow-gold">{formData.discord_username}</strong></span>
                </li>
                <li className="flex items-start gap-3">
                  <span className="bg-wow-gold text-black rounded-full w-6 h-6 flex items-center justify-center text-sm font-bold shrink-0">4</span>
                  <span>Our team will review and onboard you</span>
                </li>
              </ol>
            </div>
            <a
              href="https://discord.gg/infinityboost"
              target="_blank"
              rel="noopener noreferrer"
              className="btn-primary px-8 py-3 inline-flex items-center gap-2"
            >
              <svg className="w-5 h-5" fill="currentColor" viewBox="0 0 24 24">
                <path d="M20.317 4.37a19.791 19.791 0 0 0-4.885-1.515.074.074 0 0 0-.079.037c-.21.375-.444.864-.608 1.25a18.27 18.27 0 0 0-5.487 0 12.64 12.64 0 0 0-.617-1.25.077.077 0 0 0-.079-.037A19.736 19.736 0 0 0 3.677 4.37a.07.07 0 0 0-.032.027C.533 9.046-.32 13.58.099 18.057a.082.082 0 0 0 .031.057 19.9 19.9 0 0 0 5.993 3.03.078.078 0 0 0 .084-.028 14.09 14.09 0 0 0 1.226-1.994.076.076 0 0 0-.041-.106 13.107 13.107 0 0 1-1.872-.892.077.077 0 0 1-.008-.128 10.2 10.2 0 0 0 .372-.292.074.074 0 0 1 .077-.01c3.928 1.793 8.18 1.793 12.062 0a.074.074 0 0 1 .078.01c.12.098.246.198.373.292a.077.077 0 0 1-.006.127 12.299 12.299 0 0 1-1.873.892.077.077 0 0 0-.041.107c.36.698.772 1.362 1.225 1.993a.076.076 0 0 0 .084.028 19.839 19.839 0 0 0 6.002-3.03.077.077 0 0 0 .032-.054c.5-5.177-.838-9.674-3.549-13.66a.061.061 0 0 0-.031-.03zM8.02 15.33c-1.183 0-2.157-1.085-2.157-2.419 0-1.333.956-2.419 2.157-2.419 1.21 0 2.176 1.096 2.157 2.42 0 1.333-.956 2.418-2.157 2.418zm7.975 0c-1.183 0-2.157-1.085-2.157-2.419 0-1.333.955-2.419 2.157-2.419 1.21 0 2.176 1.096 2.157 2.42 0 1.333-.946 2.418-2.157 2.418z"/>
              </svg>
              Join Discord
            </a>
          </div>
        </div>
      </>
    )
  }

  return (
    <>
      <SEO
        title="Become an Advertiser | Earn Gold with Infinity Boost"
        description="Join Infinity Boost as an advertiser and earn gold commissions by bringing in customers. No boosting required - just find customers and earn. Flexible hours, great community."
        keywords="WoW advertiser job, become advertiser, WoW boost sales, earn gold advertising, boost community job, WoW gold earning, advertiser recruitment"
      />
      <div className="py-8 sm:py-12">
        <div className="container mx-auto px-4 max-w-4xl">
          {/* Hero Section */}
          <div className="text-center mb-8 sm:mb-12">
            <h1 className="text-3xl sm:text-4xl lg:text-5xl font-bold text-wow-gold mb-4">
              Become an Advertiser
            </h1>
            <p className="text-gray-300 text-lg max-w-2xl mx-auto">
              Earn gold commissions by finding customers for our boosting services.
              No boosting skills required - just be social and earn!
            </p>
          </div>

          {/* Benefits Grid */}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-6 mb-12">
            <div className="card p-6 text-center border border-purple-500/30 bg-gradient-to-b from-purple-500/10 to-transparent">
              <div className="text-4xl mb-3">💰</div>
              <h3 className="text-xl font-bold mb-2 text-purple-400">Great Commissions</h3>
              <p className="text-gray-400 text-sm">
                Earn 10-15% commission on every order you bring in. Top advertisers make 200K+ gold/week.
              </p>
            </div>
            <div className="card p-6 text-center border border-purple-500/30 bg-gradient-to-b from-purple-500/10 to-transparent">
              <div className="text-4xl mb-3">🕐</div>
              <h3 className="text-xl font-bold mb-2 text-purple-400">Flexible Hours</h3>
              <p className="text-gray-400 text-sm">
                Work when you want. Advertise in Trade chat, Discord, or wherever you hang out.
              </p>
            </div>
            <div className="card p-6 text-center border border-purple-500/30 bg-gradient-to-b from-purple-500/10 to-transparent">
              <div className="text-4xl mb-3">🎮</div>
              <h3 className="text-xl font-bold mb-2 text-purple-400">No Boosting Required</h3>
              <p className="text-gray-400 text-sm">
                You don't need to be a skilled player. Just find customers - we handle the rest.
              </p>
            </div>
          </div>

          {/* How It Works */}
          <div className="card p-6 mb-8">
            <h2 className="text-2xl font-bold mb-6 text-center">How It Works</h2>
            <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
              <div className="text-center">
                <div className="w-12 h-12 bg-purple-500/20 rounded-full flex items-center justify-center mx-auto mb-3">
                  <span className="text-purple-400 font-bold text-xl">1</span>
                </div>
                <h3 className="font-bold mb-1">Apply</h3>
                <p className="text-gray-400 text-sm">Fill out this form and join our Discord</p>
              </div>
              <div className="text-center">
                <div className="w-12 h-12 bg-purple-500/20 rounded-full flex items-center justify-center mx-auto mb-3">
                  <span className="text-purple-400 font-bold text-xl">2</span>
                </div>
                <h3 className="font-bold mb-1">Get Approved</h3>
                <p className="text-gray-400 text-sm">Quick review by our team</p>
              </div>
              <div className="text-center">
                <div className="w-12 h-12 bg-purple-500/20 rounded-full flex items-center justify-center mx-auto mb-3">
                  <span className="text-purple-400 font-bold text-xl">3</span>
                </div>
                <h3 className="font-bold mb-1">Find Customers</h3>
                <p className="text-gray-400 text-sm">Advertise in Trade chat, Discord, forums</p>
              </div>
              <div className="text-center">
                <div className="w-12 h-12 bg-purple-500/20 rounded-full flex items-center justify-center mx-auto mb-3">
                  <span className="text-purple-400 font-bold text-xl">4</span>
                </div>
                <h3 className="font-bold mb-1">Earn Gold</h3>
                <p className="text-gray-400 text-sm">Get paid for every completed order</p>
              </div>
            </div>
          </div>

          {/* Login Required */}
          {!isAuthenticated && (
            <div className="card p-8 text-center">
              <div className="text-5xl mb-4">🔐</div>
              <h2 className="text-2xl font-bold mb-4">Login Required</h2>
              <p className="text-gray-400 mb-6">
                Please log in with Discord to apply as an advertiser.
              </p>
              <button onClick={handleLogin} className="btn-primary px-8 py-3 inline-flex items-center gap-2">
                <svg className="w-5 h-5" fill="currentColor" viewBox="0 0 24 24">
                  <path d="M20.317 4.37a19.791 19.791 0 0 0-4.885-1.515.074.074 0 0 0-.079.037c-.21.375-.444.864-.608 1.25a18.27 18.27 0 0 0-5.487 0 12.64 12.64 0 0 0-.617-1.25.077.077 0 0 0-.079-.037A19.736 19.736 0 0 0 3.677 4.37a.07.07 0 0 0-.032.027C.533 9.046-.32 13.58.099 18.057a.082.082 0 0 0 .031.057 19.9 19.9 0 0 0 5.993 3.03.078.078 0 0 0 .084-.028 14.09 14.09 0 0 0 1.226-1.994.076.076 0 0 0-.041-.106 13.107 13.107 0 0 1-1.872-.892.077.077 0 0 1-.008-.128 10.2 10.2 0 0 0 .372-.292.074.074 0 0 1 .077-.01c3.928 1.793 8.18 1.793 12.062 0a.074.074 0 0 1 .078.01c.12.098.246.198.373.292a.077.077 0 0 1-.006.127 12.299 12.299 0 0 1-1.873.892.077.077 0 0 0-.041.107c.36.698.772 1.362 1.225 1.993a.076.076 0 0 0 .084.028 19.839 19.839 0 0 0 6.002-3.03.077.077 0 0 0 .032-.054c.5-5.177-.838-9.674-3.549-13.66a.061.061 0 0 0-.031-.03zM8.02 15.33c-1.183 0-2.157-1.085-2.157-2.419 0-1.333.956-2.419 2.157-2.419 1.21 0 2.176 1.096 2.157 2.42 0 1.333-.956 2.418-2.157 2.418zm7.975 0c-1.183 0-2.157-1.085-2.157-2.419 0-1.333.955-2.419 2.157-2.419 1.21 0 2.176 1.096 2.157 2.42 0 1.333-.946 2.418-2.157 2.418z"/>
                </svg>
                Login with Discord
              </button>
            </div>
          )}

          {/* Application Form */}
          {isAuthenticated && (
            <div className="card p-6 sm:p-8">
              <h2 className="text-2xl font-bold mb-6">Advertiser Application</h2>
              <form onSubmit={handleSubmit} className="space-y-6">
                {/* Discord Info (Auto-filled) */}
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div>
                    <label className="block text-sm font-medium mb-2">Discord Username</label>
                    <input
                      type="text"
                      value={formData.discord_username}
                      disabled
                      className="input bg-gray-700/50 cursor-not-allowed"
                    />
                  </div>
                  <div>
                    <label className="block text-sm font-medium mb-2">Region</label>
                    <select
                      value={formData.region}
                      onChange={(e) => setFormData({ ...formData, region: e.target.value })}
                      className="input"
                    >
                      {regionOptions.map(opt => (
                        <option key={opt.value} value={opt.value}>{opt.label}</option>
                      ))}
                    </select>
                  </div>
                </div>

                {/* Character Info */}
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div>
                    <label className="block text-sm font-medium mb-2">Main Character Name</label>
                    <input
                      type="text"
                      value={formData.character_name}
                      onChange={(e) => setFormData({ ...formData, character_name: e.target.value })}
                      placeholder="Your main character"
                      className="input"
                      required
                    />
                  </div>
                  <div>
                    <label className="block text-sm font-medium mb-2">Realm</label>
                    <input
                      type="text"
                      value={formData.character_realm}
                      onChange={(e) => setFormData({ ...formData, character_realm: e.target.value })}
                      placeholder="e.g., Ravencrest"
                      className="input"
                      required
                    />
                  </div>
                </div>

                {/* Experience */}
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div>
                    <label className="block text-sm font-medium mb-2">Advertising Experience</label>
                    <select
                      value={formData.experience_level}
                      onChange={(e) => setFormData({ ...formData, experience_level: e.target.value })}
                      className="input"
                    >
                      {experienceLevels.map(opt => (
                        <option key={opt.value} value={opt.value}>{opt.label}</option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="block text-sm font-medium mb-2">Weekly Availability</label>
                    <select
                      value={formData.availability}
                      onChange={(e) => setFormData({ ...formData, availability: e.target.value })}
                      className="input"
                    >
                      {availabilityOptions.map(opt => (
                        <option key={opt.value} value={opt.value}>{opt.label}</option>
                      ))}
                    </select>
                  </div>
                </div>

                {/* Languages */}
                <div>
                  <label className="block text-sm font-medium mb-2">Languages You Speak</label>
                  <input
                    type="text"
                    value={formData.languages}
                    onChange={(e) => setFormData({ ...formData, languages: e.target.value })}
                    placeholder="e.g., English, Spanish, German"
                    className="input"
                    required
                  />
                </div>

                {/* Previous Communities */}
                <div>
                  <label className="block text-sm font-medium mb-2">Previous Communities (Optional)</label>
                  <input
                    type="text"
                    value={formData.previous_communities}
                    onChange={(e) => setFormData({ ...formData, previous_communities: e.target.value })}
                    placeholder="Names of communities you've advertised for (if any)"
                    className="input"
                  />
                </div>

                {/* Why Join */}
                <div>
                  <label className="block text-sm font-medium mb-2">Why do you want to join?</label>
                  <textarea
                    value={formData.why_join}
                    onChange={(e) => setFormData({ ...formData, why_join: e.target.value })}
                    placeholder="Tell us a bit about yourself and why you'd be a great advertiser..."
                    rows={4}
                    className="input"
                    required
                  />
                </div>

                {/* Submit */}
                <div className="flex flex-col sm:flex-row gap-4 items-center justify-between pt-4 border-t border-gray-700">
                  <p className="text-sm text-gray-400">
                    By applying, you agree to follow our community guidelines.
                  </p>
                  <button type="submit" className="btn-primary px-8 py-3 w-full sm:w-auto">
                    Submit Application
                  </button>
                </div>
              </form>
            </div>
          )}

          {/* FAQ Section */}
          <div className="mt-12">
            <h2 className="text-2xl font-bold mb-6 text-center">Frequently Asked Questions</h2>
            <div className="space-y-4">
              <div className="card p-4">
                <h3 className="font-bold text-purple-400 mb-2">How much can I earn?</h3>
                <p className="text-gray-400 text-sm">
                  Earnings depend on your activity. Active advertisers earn 50K-200K+ gold per week.
                  You get 10-15% commission on every order.
                </p>
              </div>
              <div className="card p-4">
                <h3 className="font-bold text-purple-400 mb-2">Do I need to be online at specific times?</h3>
                <p className="text-gray-400 text-sm">
                  No! Work whenever you want. Advertise during peak hours for best results,
                  but there's no schedule or minimum hours.
                </p>
              </div>
              <div className="card p-4">
                <h3 className="font-bold text-purple-400 mb-2">What do I need to do?</h3>
                <p className="text-gray-400 text-sm">
                  Find customers in Trade chat, LFG, Discord servers, forums, etc.
                  Direct them to our services, help with orders, and get paid!
                </p>
              </div>
              <div className="card p-4">
                <h3 className="font-bold text-purple-400 mb-2">How do I get paid?</h3>
                <p className="text-gray-400 text-sm">
                  Commissions are tracked automatically. You can withdraw your gold earnings
                  weekly via in-game trade.
                </p>
              </div>
            </div>
          </div>
        </div>
      </div>
    </>
  )
}

export default BecomeAdvertiser
