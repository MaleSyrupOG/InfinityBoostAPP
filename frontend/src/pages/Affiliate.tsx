import { counted, formatDate, formatGold, formatPercent } from '../utils/format'
import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router'
import { toast } from 'sonner'
import { marketingApi, AffiliateProfile, AffiliateReferral, type AffiliateTier } from '../services/api'
import { useAuth } from '../context/AuthContext'
import { SEO } from '../components/SEO'
import { Users, Link2, ShoppingCart, Coins } from 'lucide-react'
import InfinityLoader from '../components/InfinityLoader'
import LoginButton from '../components/LoginButton'
import { FailedQuery } from '../components/ui/QueryError'
import { ROUTES } from '../constants/routes'
import { useFriendReward } from '../hooks/useConfig'
import { apiReason } from '../utils/apiError'
import { copy } from '../utils/copy'
import { owedText } from '../utils/handOver'

const OF_ADVERTISERS = 'An order that an advertiser books for them pays the advertiser for the customer, and gives you no commission.'
const BEFORE = 'Your code only works before their first order. If an advertiser has booked an order for them, it is too late for your code.'
const AS_BALANCE = 'It pays your own orders here: no gold is sent to you in the game.'
const START = 'text-base sm:text-lg px-8 py-3 btn-primary shadow-lg shadow-wow-gold/20'

const affiliateSEO = (
  <SEO
    title="Affiliate Program | Balance for the Customers That You Bring"
    description="Share your affiliate link and earn a commission on the WoW boosts that your customers order, as balance for your own orders."
    keywords="WoW affiliate program, boost affiliate, affiliate link, WoW boost commission"
  />
)

/** What a tier asks for. The two numbers have to be reached, as the API does it. */
const asksFor = ({ min_referrals, min_total_gold }: AffiliateTier) => min_referrals || min_total_gold
  ? `${counted(min_referrals, 'customer')} with a completed order, and ${formatGold(min_total_gold)} in all their orders` : 'You start here'

/** What each tier gives and asks for, as the API says it, with the one of an affiliate. */
function Tiers({ mine }: { mine?: AffiliateProfile }) {
  const query = useQuery({ queryKey: ['affiliate', 'tiers'], queryFn: () => marketingApi.getAffiliateTiers(), staleTime: 5 * 60 * 1000 })
  const tiers = query.data?.data?.tiers

  return (
    <div className="card p-4 sm:p-6 mb-8">
      <h2 id="affiliate-tiers" className="text-xl font-bold mb-1">What You Earn</h2>
      {mine && (
        <p className="text-gray-400 text-sm">
          You have {counted(mine.successful_referrals, 'customer')} with a completed order, and {formatGold(mine.total_gold_generated)} in all their orders.
        </p>
      )}
      {query.isLoadingError ? <div className="mt-4"><FailedQuery query={query} what="the tiers" /></div>
        : !tiers ? <div className="h-40 mt-4 rounded bg-wow-accent/30 animate-pulse" aria-hidden="true" /> : <>
          <table aria-labelledby="affiliate-tiers" className="w-full text-sm mt-4">
            <thead>
              <tr className="border-b border-gray-700 text-gray-400 text-left">
                <th className="py-2 pr-3">Tier</th>
                <th className="py-2 pr-3">Commission</th>
                <th className="py-2">What it asks for</th>
              </tr>
            </thead>
            <tbody>
              {tiers.map((tier) => (
                <tr key={tier.tier} className={`border-b border-gray-800 last:border-0 align-top ${tier.tier === mine?.tier ? 'bg-wow-gold/10' : ''}`}>
                  <td className="py-3 pr-3 font-bold" style={{ color: tier.color }}>
                    {tier.name}
                    {tier.tier === mine?.tier && <span className="block text-xs font-normal text-wow-gold">Your tier</span>}
                  </td>
                  <td className="py-3 pr-3 text-wow-gold font-bold">{formatPercent(tier.commission_rate)}</td>
                  <td className="py-3 text-gray-300">{asksFor(tier)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="text-sm text-gray-400 mt-4">
            The commission and the tiers count the gold paid for each order, after discounts and without the balance used in it.
          </p>
        </>}
    </div>
  )
}

/** Its reward is said by the API, and while it is off nobody is sent to it. */
function OtherProgram() {
  const reward = useFriendReward()
  if (!reward) return null
  return (
    <p role="note" className="text-sm text-gray-400">
      Bring a friend is another program: {reward}. Its code is in <Link to={ROUTES.dashboard} className="text-wow-gold hover:underline">My Orders</Link>.
    </p>
  )
}

function Affiliate() {
  const { isAuthenticated, isUnread } = useAuth()
  const queryClient = useQueryClient()
  const [customCode, setCustomCode] = useState('')
  const [copied, setCopied] = useState(false)

  const account = useQuery({
    queryKey: ['affiliate', 'me'],
    queryFn: () => marketingApi.getMyAffiliate(),
    enabled: isAuthenticated,
  })
  const { data: affiliateData, isLoading } = account

  const enrollMutation = useMutation({
    mutationFn: () => marketingApi.enrollAsAffiliate(),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['affiliate'] })
    },
    onError: (error) => toast.error(apiReason(error, 'You could not join the program. Please try again.')),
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

  if (isAuthenticated && isLoading) {
    return (
      <div className="py-12">
        <div className="container mx-auto px-4 flex flex-col items-center gap-4">
          <InfinityLoader size="lg" color="gold" />
        </div>
      </div>
    )
  }

  // They can be in it already, so nothing asks them to join
  if (isAuthenticated && account.isLoadingError) {
    return (
      <>
        {affiliateSEO}
        <div className="container mx-auto px-4 max-w-xl py-12"><FailedQuery query={account} what="your affiliate account" /></div>
      </>
    )
  }

  // What the program is, for whoever is not in it yet
  if (!enrolled) {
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
                Bring Customers, Earn <span className="text-wow-gold text-glow-gold">Balance</span>
              </h1>
              <p className="text-midnight-silver/80 text-base sm:text-lg max-w-2xl mx-auto mb-8">
                Share your affiliate link and earn a commission on the orders that your customers make themselves. {AS_BALANCE}
              </p>
              {isAuthenticated ? (
                <button onClick={() => enrollMutation.mutate()} disabled={enrollMutation.isPending} className={START}>
                  {enrollMutation.isPending ? 'Enrolling...' : 'Become an Affiliate'}
                </button>
              ) : !isUnread && <LoginButton className={START} />}
            </div>
            <div className="absolute bottom-0 left-0 right-0 h-24 bg-gradient-to-t from-wow-bg to-transparent" />
          </section>

          {/* How It Works */}
          <section className="py-12 sm:py-20">
            <div className="container mx-auto px-4">
              <h2 className="text-2xl sm:text-3xl font-bold text-center mb-8 sm:mb-12">How It Works</h2>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-6 sm:gap-8 max-w-4xl mx-auto">
                {[
                  { icon: Link2, title: 'Share Your Link', description: 'You get a link and a code. The code can be the word that you want.' },
                  { icon: ShoppingCart, title: 'Your Customers Order', description: 'Whoever comes with your link, or writes your code in their order, is your customer.' },
                  { icon: Coins, title: 'You Earn', description: 'When an order that they make themselves is completed, your commission is in your balance.' },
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
              <p className="text-sm text-midnight-silver/70 text-center max-w-2xl mx-auto mt-8">{BEFORE} {OF_ADVERTISERS}</p>
            </div>
          </section>

          <div className="container mx-auto px-4 max-w-4xl pb-12 sm:pb-20">
            <Tiers />
            <OtherProgram />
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

        {!!affiliate?.owes && (
          <p role="status" className="bg-red-500/10 border border-red-500/50 rounded p-4 mb-8 text-sm text-red-400 break-words">
            {owedText(affiliate.owes)} A commission that you had used was taken back, because its order was cancelled or undone.
          </p>
        )}

        {/* Stats Overview */}
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-8">
          <div className="card p-4 text-center">
            <p className="text-gray-500 text-xs mb-1">Customers Who Ordered</p>
            <p className="text-2xl font-bold text-wow-gold">{affiliate?.successful_referrals || 0}<span className="text-gray-500 text-sm">/{affiliate?.total_referrals || 0}</span></p>
          </div>
          <div className="card p-4 text-center">
            <p className="text-gray-500 text-xs mb-1">Conversion Rate</p>
            <p className="text-2xl font-bold text-purple-400">{formatPercent(affiliateData?.data?.conversion_rate || 0)}</p>
          </div>
          <div className="card p-4 text-center">
            <p className="text-gray-500 text-xs mb-1">Earned</p>
            <p className="text-2xl font-bold text-green-400">{formatGold(affiliate?.total_earnings || 0)}</p>
          </div>
          <div className="card p-4 text-center">
            <p className="text-gray-500 text-xs mb-1">Balance</p>
            <p className="text-2xl font-bold text-blue-400">{formatGold(affiliate?.available_balance || 0)}</p>
          </div>
        </div>

        <Tiers mine={affiliate} />

        {/* Their link */}
        <div className="card p-6 mb-8">
          <h2 className="text-xl font-bold mb-4">Your Affiliate Link</h2>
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
              <p className="text-gray-400 text-sm mt-2">{BEFORE}</p>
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

        {/* Who came with it */}
        <div className="card p-6 mb-8">
          <h2 className="text-xl font-bold mb-1">Your Customers</h2>
          <p className="text-gray-400 text-sm mb-4">It counts the orders that gave you a commission.</p>
          {(affiliateData?.data?.referrals || []).length === 0 ? (
            <div className="text-center py-8">
              <div className="text-4xl mb-3">🔗</div>
              <p className="text-gray-400 mb-2">No customers yet</p>
              <p className="text-gray-500 text-sm">Whoever comes with your link is here.</p>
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
            When an order that your customers make themselves is completed, your commission is in your balance. {AS_BALANCE} Turn it on when you order.
            {' '}{OF_ADVERTISERS}
          </p>
        </div>
        <div className="mt-8"><OtherProgram /></div>
        </div>
      </div>
    </>
  )
}

export default Affiliate
