import { formatDate, formatGold, formatPercent } from '../utils/format'
import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { marketingApi, AffiliateProfile, AffiliateReferral } from '../services/api'
import { useAuth } from '../context/AuthContext'
import { SEO } from '../components/SEO'
import { Users, Link2, ShoppingCart, Coins, Wallet, Hash, BarChart3, CircleDollarSign } from 'lucide-react'
import InfinityLoader from '../components/InfinityLoader'
import { buildOAuthState } from '../utils/security'
import { copy } from '../utils/copy'

const OF_ADVERTISERS = 'An order that an advertiser books for them pays the advertiser for the customer, and gives you no commission.'

const affiliateSEO = (
  <SEO
    title="Affiliate Program | Earn Gold Referring WoW Players"
    description="Join Infinity Boost's affiliate program and earn gold commissions by referring new customers. Share your unique link and earn on the WoW boosts that they order."
    keywords="WoW affiliate program, earn WoW gold, referral program, boost affiliate, WoW gold commission, refer friends WoW, boost referral rewards"
  />
)

function Affiliate() {
  const { isAuthenticated, isUnread } = useAuth()
  const queryClient = useQueryClient()
  const [customCode, setCustomCode] = useState('')
  const [copied, setCopied] = useState(false)

  const { data: affiliateData, isLoading } = useQuery({
    queryKey: ['affiliate', 'me'],
    queryFn: () => marketingApi.getMyAffiliate(),
    enabled: isAuthenticated,
  })

  const enrollMutation = useMutation({
    mutationFn: () => marketingApi.enrollAsAffiliate(),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['affiliate'] })
    },
  })

  const setCodeMutation = useMutation({
    mutationFn: (code: string) => marketingApi.setCustomCode(code),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['affiliate'] })
      setCustomCode('')
    },
  })

  const affiliate = affiliateData?.data?.affiliate as AffiliateProfile | undefined
  const enrolled = affiliateData?.data?.enrolled

  const copyLink = async () => {
    if (affiliate && await copy('Link', `${window.location.origin}${affiliate.referral_link}`)) {
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    }
  }

  if (!isAuthenticated) {
    return (
      <>
        {affiliateSEO}
        <div>
          {/* Hero */}
          <section className="relative py-16 sm:py-24 overflow-hidden midnight-hero">
            <div className="absolute inset-0 void-particles opacity-40" />
            <div className="absolute top-1/3 left-1/4 w-64 h-64 bg-midnight-purple/20 rounded-full blur-3xl void-pulse" />

            <div className="container mx-auto px-4 relative z-10 text-center">
              <div className="w-16 h-16 sm:w-20 sm:h-20 bg-gradient-to-br from-midnight-purple to-midnight-ethereal rounded-full flex items-center justify-center mx-auto mb-6 shadow-lg shadow-midnight-purple/30">
                <Users className="w-8 h-8 sm:w-10 sm:h-10 text-white" />
              </div>
              <h1 className="text-3xl sm:text-4xl md:text-5xl font-bold mb-4">
                Earn <span className="text-wow-gold text-glow-gold">Gold</span> by Referring Friends
              </h1>
              <p className="text-midnight-silver/80 text-base sm:text-lg max-w-2xl mx-auto mb-8">
                Share your unique affiliate link, earn commission on every order that your friends make themselves.
                No minimum payout, real-time tracking, completely free to join.
              </p>
              {!isUnread && <a
                href="https://discord.com/api/oauth2/authorize"
                onClick={async (e) => {
                  e.preventDefault()
                  try {
                    const state = await buildOAuthState('/affiliate')
                    const params = new URLSearchParams({
                      client_id: import.meta.env.VITE_DISCORD_CLIENT_ID || '',
                      redirect_uri: import.meta.env.VITE_DISCORD_REDIRECT_URI || `${window.location.origin}/auth/callback`,
                      response_type: 'code',
                      scope: 'identify',
                      state,
                    })
                    window.location.href = `https://discord.com/api/oauth2/authorize?${params}`
                  } catch {
                    toast.error('Unable to connect to authentication service. Please try again.')
                  }
                }}
                className="btn-primary text-base sm:text-lg px-8 py-3 inline-flex items-center gap-2 shadow-lg shadow-wow-gold/20"
              >
                <svg className="w-5 h-5" fill="currentColor" viewBox="0 0 24 24">
                  <path d="M20.317 4.37a19.791 19.791 0 0 0-4.885-1.515.074.074 0 0 0-.079.037c-.21.375-.444.864-.608 1.25a18.27 18.27 0 0 0-5.487 0 12.64 12.64 0 0 0-.617-1.25.077.077 0 0 0-.079-.037A19.736 19.736 0 0 0 3.677 4.37a.07.07 0 0 0-.032.027C.533 9.046-.32 13.58.099 18.057a.082.082 0 0 0 .031.057 19.9 19.9 0 0 0 5.993 3.03.078.078 0 0 0 .084-.028c.462-.63.874-1.295 1.226-1.994a.076.076 0 0 0-.041-.106 13.107 13.107 0 0 1-1.872-.892.077.077 0 0 1-.008-.128 10.2 10.2 0 0 0 .372-.292.074.074 0 0 1 .077-.01c3.928 1.793 8.18 1.793 12.062 0a.074.074 0 0 1 .078.01c.12.098.246.198.373.292a.077.077 0 0 1-.006.127 12.299 12.299 0 0 1-1.873.892.077.077 0 0 0-.041.107c.36.698.772 1.362 1.225 1.993a.076.076 0 0 0 .084.028 19.839 19.839 0 0 0 6.002-3.03.077.077 0 0 0 .032-.054c.5-5.177-.838-9.674-3.549-13.66a.061.061 0 0 0-.031-.03z" />
                </svg>
                Login with Discord to Start Earning
              </a>}
            </div>
            <div className="absolute bottom-0 left-0 right-0 h-24 bg-gradient-to-t from-wow-bg to-transparent" />
          </section>

          {/* How It Works */}
          <section className="py-12 sm:py-20">
            <div className="container mx-auto px-4">
              <h2 className="text-2xl sm:text-3xl font-bold text-center mb-8 sm:mb-12">How It Works</h2>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-6 sm:gap-8 max-w-4xl mx-auto">
                {[
                  { icon: Link2, title: 'Share Your Link', description: 'Get a unique referral link and custom code to share with friends and communities.' },
                  { icon: ShoppingCart, title: 'Friends Order', description: 'When someone uses your link and places an order, it gets tracked automatically.' },
                  { icon: Coins, title: 'You Earn', description: 'Receive gold commission for each order that they make and complete. Use it as discount on your orders.' },
                ].map((step, index) => {
                  const Icon = step.icon
                  return (
                    <div key={step.title} className="text-center relative">
                      {index < 2 && (
                        <div className="hidden sm:block absolute top-6 left-[calc(50%+2rem)] w-[calc(100%-4rem)] border-t-2 border-dashed border-midnight-purple/40" />
                      )}
                      <div className="relative z-10">
                        <div className="w-12 h-12 sm:w-14 sm:h-14 bg-gradient-to-br from-midnight-purple to-midnight-ethereal rounded-full flex items-center justify-center mx-auto mb-4 shadow-lg shadow-midnight-purple/30">
                          <Icon className="w-6 h-6 sm:w-7 sm:h-7 text-white" />
                        </div>
                      </div>
                      <h3 className="text-lg font-bold mb-2">{step.title}</h3>
                      <p className="text-sm text-midnight-silver/70">{step.description}</p>
                    </div>
                  )
                })}
              </div>
              <p className="text-sm text-midnight-silver/70 text-center max-w-2xl mx-auto mt-8">{OF_ADVERTISERS}</p>
            </div>
          </section>

          <div className="midnight-divider" />

          {/* Benefits */}
          <section className="py-12 sm:py-20 bg-wow-card relative overflow-hidden">
            <div className="absolute inset-0 bg-gradient-to-b from-midnight-void/30 to-transparent" />
            <div className="container mx-auto px-4 relative">
              <h2 className="text-2xl sm:text-3xl font-bold text-center mb-8 sm:mb-12">Why Join?</h2>
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 sm:gap-6 max-w-5xl mx-auto">
                {[
                  { icon: CircleDollarSign, title: 'Passive Income', description: 'Earn gold commission on the orders of your customers without any effort after sharing.' },
                  { icon: Wallet, title: 'No Minimum', description: 'Use your earnings as a discount immediately. No minimum balance required.' },
                  { icon: Hash, title: 'Custom Code', description: 'Set a memorable custom referral code that represents you or your community.' },
                  { icon: BarChart3, title: 'Real-time Dashboard', description: 'Track clicks, conversions, and earnings in a live dashboard after enrolling.' },
                ].map((benefit) => {
                  const Icon = benefit.icon
                  return (
                    <div key={benefit.title} className="card ethereal-glow border border-midnight-purple/20 p-5 text-center">
                      <div className="w-11 h-11 bg-gradient-to-br from-wow-gold/20 to-amber-600/20 rounded-full flex items-center justify-center mx-auto mb-3">
                        <Icon className="w-5 h-5 text-wow-gold" />
                      </div>
                      <h3 className="font-bold text-white mb-1">{benefit.title}</h3>
                      <p className="text-xs text-midnight-silver/70">{benefit.description}</p>
                    </div>
                  )
                })}
              </div>
            </div>
          </section>
        </div>
      </>
    )
  }

  if (isLoading) {
    return (
      <div className="py-12">
        <div className="container mx-auto px-4 flex flex-col items-center gap-4">
          <InfinityLoader size="lg" color="gold" />
        </div>
      </div>
    )
  }

  // Not enrolled - show signup
  if (!enrolled) {
    return (
      <>
        {affiliateSEO}
        <div className="py-12">
          <div className="container mx-auto px-4 max-w-4xl">
            <div className="text-center mb-12">
              <div className="text-6xl mb-4">🤝</div>
              <h1 className="text-3xl font-bold mb-4">Join Our Affiliate Program</h1>
            <p className="text-gray-400 max-w-2xl mx-auto">
              Earn gold commissions by referring new customers. Share your unique link and earn on every order that your customers make themselves.
            </p>
          </div>

          {/* Benefits */}
          <div className="card p-6 mb-8">
            <h2 className="text-xl font-bold mb-4">How It Works</h2>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
              <div className="text-center">
                <div className="text-3xl mb-2">🔗</div>
                <h3 className="font-bold mb-1">Share Your Link</h3>
                <p className="text-gray-400 text-sm">
                  Get a unique referral link to share with friends
                </p>
              </div>
              <div className="text-center">
                <div className="text-3xl mb-2">🛒</div>
                <h3 className="font-bold mb-1">They Order</h3>
                <p className="text-gray-400 text-sm">
                  When someone uses your link and places an order
                </p>
              </div>
              <div className="text-center">
                <div className="text-3xl mb-2">💰</div>
                <h3 className="font-bold mb-1">You Earn</h3>
                <p className="text-gray-400 text-sm">
                  Receive commission for each order that they make and complete
                </p>
              </div>
            </div>
            <p className="text-gray-400 text-sm text-center mt-6">{OF_ADVERTISERS}</p>
          </div>

          <div className="text-center">
            <button
              onClick={() => enrollMutation.mutate()}
              disabled={enrollMutation.isPending}
              className="btn-primary px-8 py-3 text-lg"
            >
              {enrollMutation.isPending ? 'Enrolling...' : 'Become an Affiliate'}
            </button>
          </div>
          </div>
        </div>
      </>
    )
  }

  // Enrolled - show dashboard
  return (
    <>
      {affiliateSEO}
      <div className="py-8 sm:py-12">
        <div className="container mx-auto px-4 max-w-6xl">
          <h1 className="text-3xl font-bold mb-8">Affiliate Dashboard</h1>

        {/* Stats Overview */}
        <div className="grid grid-cols-2 md:grid-cols-5 gap-4 mb-8">
          <div className="card p-4 text-center">
            <p className="text-gray-500 text-xs mb-1">Referrals</p>
            <p className="text-2xl font-bold text-wow-gold">{affiliate?.successful_referrals || 0}<span className="text-gray-500 text-sm">/{affiliate?.total_referrals || 0}</span></p>
          </div>
          <div className="card p-4 text-center">
            <p className="text-gray-500 text-xs mb-1">Conversion Rate</p>
            <p className="text-2xl font-bold text-purple-400">{formatPercent(affiliateData?.data?.conversion_rate || 0)}</p>
          </div>
          <div className="card p-4 text-center">
            <p className="text-gray-500 text-xs mb-1">Pending Earnings</p>
            <p className="text-2xl font-bold text-yellow-400">{formatGold(affiliateData?.data?.pending_earnings || 0)}</p>
          </div>
          <div className="card p-4 text-center">
            <p className="text-gray-500 text-xs mb-1">Confirmed Earnings</p>
            <p className="text-2xl font-bold text-green-400">{formatGold(affiliateData?.data?.confirmed_earnings || 0)}</p>
          </div>
          <div className="card p-4 text-center">
            <p className="text-gray-500 text-xs mb-1">Available Balance</p>
            <p className="text-2xl font-bold text-blue-400">{formatGold(affiliate?.available_balance || 0)}</p>
          </div>
        </div>

        {/* Referral Link */}
        <div className="card p-6 mb-8">
          <h2 className="text-xl font-bold mb-4">Your Referral Link</h2>
          <div className="flex flex-col md:flex-row gap-4">
            <div className="flex-1">
              <div className="flex">
                <input
                  type="text"
                  value={`${window.location.origin}${affiliate?.referral_link}`}
                  readOnly
                  className="input flex-1 rounded-r-none bg-gray-800"
                />
                <button
                  onClick={copyLink}
                  className="btn-primary rounded-l-none px-4"
                >
                  {copied ? 'Copied!' : 'Copy'}
                </button>
              </div>
              <p className="text-gray-500 text-sm mt-2">
                Your code: <span className="text-wow-gold font-mono">{affiliate?.active_code}</span>
              </p>
            </div>
          </div>

          {/* Custom Code */}
          <div className="mt-6 pt-6 border-t border-gray-700">
            <h3 className="font-bold mb-2">Set Custom Code</h3>
            <div className="flex gap-2">
              <input
                type="text"
                value={customCode}
                onChange={(e) => setCustomCode(e.target.value.toUpperCase())}
                placeholder="MYCODE"
                className="input w-48"
                maxLength={20}
              />
              <button
                onClick={() => setCodeMutation.mutate(customCode)}
                disabled={!customCode || setCodeMutation.isPending}
                className="btn-primary"
              >
                {setCodeMutation.isPending ? 'Setting...' : 'Set Code'}
              </button>
            </div>
            {setCodeMutation.isError && (
              <p className="text-red-400 text-sm mt-1">Code is already taken</p>
            )}
          </div>
        </div>

        {/* Referral History */}
        <div className="card p-6 mb-8">
          <h2 className="text-xl font-bold mb-1">Referral History</h2>
          <p className="text-gray-400 text-sm mb-4">It counts the orders that gave you a commission.</p>
          {(affiliateData?.data?.referrals || []).length === 0 ? (
            <div className="text-center py-8">
              <div className="text-4xl mb-3">🔗</div>
              <p className="text-gray-400 mb-2">No referrals yet</p>
              <p className="text-gray-500 text-sm">Share your referral link above to start earning commissions!</p>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-gray-700 text-gray-400">
                    <th className="text-left py-2 px-3">Date</th>
                    <th className="text-left py-2 px-3">Customer</th>
                    <th className="text-center py-2 px-3">Purchased</th>
                    <th className="text-right py-2 px-3">Orders</th>
                    <th className="text-right py-2 px-3">Gold Spent</th>
                  </tr>
                </thead>
                <tbody>
                  {(affiliateData?.data?.referrals || []).map((ref: AffiliateReferral) => (
                    <tr key={ref.id} className="border-b border-gray-800 hover:bg-gray-800/50">
                      <td className="py-2 px-3 text-gray-400">{ref.created_at ? formatDate(ref.created_at) : '—'}</td>
                      <td className="py-2 px-3 font-mono text-xs">{ref.customer_name}</td>
                      <td className="py-2 px-3 text-center">{ref.has_purchased ? <span className="text-green-400">Yes</span> : <span className="text-gray-500">No</span>}</td>
                      <td className="py-2 px-3 text-right">{ref.total_purchases}</td>
                      <td className="py-2 px-3 text-right text-wow-gold">{ref.total_gold_spent > 0 ? `${formatGold(ref.total_gold_spent)}` : '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* Info Card */}
        <div className="card p-6 bg-gradient-to-r from-blue-500/10 to-purple-500/10">
          <h2 className="text-xl font-bold mb-2">How Your Balance Works</h2>
          <p className="text-gray-400">
            When friends use your referral link and complete orders that they make themselves, you earn commission that's added
            to your balance. {OF_ADVERTISERS} Use your balance as a discount when ordering any service at checkout!
          </p>
        </div>
        </div>
      </div>
    </>
  )
}

export default Affiliate
