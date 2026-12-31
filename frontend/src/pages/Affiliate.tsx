import { counted, formatCount, formatDate, formatGold, formatPercent } from '../utils/format'
import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router'
import { toast } from 'sonner'
import { marketingApi, AffiliateProfile, AffiliateReferral, type AffiliateTier } from '../services/api'
import { useAuth } from '../context/AuthContext'
import { SEO } from '../components/SEO'
import { Users, Link2, ShoppingCart, Coins } from 'lucide-react'
import InfinityLoader from '../components/InfinityLoader'
import LinkAndCode from '../components/LinkAndCode'
import LoginButton from '../components/LoginButton'
import TierTable from '../components/TierTable'
import { FailedQuery } from '../components/ui/QueryError'
import RowCard from '../components/ui/RowCard'
import StatCard, { StatCards } from '../components/ui/StatCard'
import { ROUTES } from '../constants/routes'
import { useFriendReward } from '../hooks/useConfig'
import { useIsPhone } from '../hooks/useIsPhone'
import { apiReason } from '../utils/apiError'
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
  ? `${counted(min_referrals, 'customer')} with a completed order, and ${formatGold(min_total_gold)} in all their orders` : 'From the start'

/** What each tier gives and asks for, as the API says it, with the one of an affiliate. */
function Tiers({ mine }: { mine?: AffiliateProfile }) {
  const query = useQuery({ queryKey: ['affiliate', 'tiers'], queryFn: () => marketingApi.getAffiliateTiers(), staleTime: 5 * 60 * 1000 })
  const tiers = query.data?.data?.tiers

  return (
    <div className="card p-4 sm:p-6 mb-8">
      <h2 className="text-lg sm:text-xl font-bold mb-1">What You Earn</h2>
      {mine && (
        <p className="text-gray-400 text-sm">
          You have {counted(mine.successful_referrals, 'customer')} with a completed order, and {formatGold(mine.total_gold_generated)} in all their orders.
        </p>
      )}
      {query.isLoadingError ? <div className="mt-4"><FailedQuery query={query} what="the tiers" /></div>
        : !tiers ? <div className="h-40 mt-4 rounded bg-wow-accent/30 animate-pulse" aria-hidden="true" /> : <>
          <div className="mt-4">
            <TierTable name="What You Earn" tiers={tiers.map((tier) => ({ tier: tier.tier, name: tier.name, commission: formatPercent(tier.commission_rate), needs: asksFor(tier), isTheirs: tier.tier === mine?.tier }))} />
          </div>
          <p className="text-sm text-gray-400 mt-4">
            The commission and the tiers count the gold paid for each order, after discounts and without the balance used in it.
          </p>
          <p className="text-sm text-gray-400 mt-2">
            Advertisers have a separate program, with their own tiers. It is in <Link to={ROUTES.joinAs('advertiser')} className="text-wow-gold hover:underline">Join Our Team</Link>.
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
      Bring a Friend is a separate program: {reward}. Its code is in <Link to={ROUTES.dashboard} className="text-wow-gold hover:underline">My Orders</Link>.
    </p>
  )
}

function Affiliate() {
  const { isAuthenticated, isUnread } = useAuth()
  const queryClient = useQueryClient()
  const [customCode, setCustomCode] = useState('')
  const isPhone = useIsPhone()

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

  const customers: AffiliateReferral[] = affiliateData?.data?.referrals || []

  if (isAuthenticated && isLoading) {
    return (
      <div className="py-12">
        <div className="container mx-auto px-4 flex flex-col items-center gap-4">
          <InfinityLoader size="lg" color="gold" />
          <p className="text-gray-400">Loading your affiliate account...</p>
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
              <h1 className="text-3xl sm:text-4xl font-bold mb-3">Bring Customers, Earn Balance</h1>
              <p className="text-gray-400 text-base sm:text-lg max-w-2xl mx-auto mb-8">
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
                  { icon: Link2, title: 'Share Your Link', description: 'You get a link and a code. You can choose your own code.' },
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
          <h1 className="text-2xl sm:text-3xl font-bold mb-6 sm:mb-8">Affiliate Dashboard</h1>

        {!!affiliate?.owes && (
          <p role="status" className="bg-red-500/10 border border-red-500/50 rounded p-4 mb-8 text-sm text-red-400 break-words">
            {owedText(affiliate.owes)} A commission that you had used was taken back, because its order was cancelled or undone.
          </p>
        )}

        <div className="mb-8">
          <StatCards className="lg:grid-cols-4">
            <StatCard label="Customers Who Ordered" value={`${formatCount(affiliate?.successful_referrals ?? 0)} of ${formatCount(affiliate?.total_referrals ?? 0)}`} note="who came" />
            <StatCard label="Conversion Rate" value={formatPercent(affiliateData?.data?.conversion_rate || 0)} note="of the people who came" />
            <StatCard label="Earned" value={formatGold(affiliate?.total_earnings || 0)} color="text-wow-gold" note="since you joined" />
            <StatCard label="Balance" value={formatGold(affiliate?.available_balance || 0)} color="text-wow-gold" note="for your own orders" />
          </StatCards>
        </div>

        <Tiers mine={affiliate} />

        {/* Their link */}
        <div className="card p-4 sm:p-6 mb-8">
          <h2 className="text-lg sm:text-xl font-bold mb-4">Your Affiliate Link</h2>
          {affiliate && <LinkAndCode link={`${window.location.origin}${affiliate.referral_link}`} code={affiliate.active_code} />}
          <p className="text-gray-400 text-sm mt-3">{BEFORE}</p>

          {/* Custom Code */}
          <div className="mt-6 pt-6 border-t border-gray-700">
            <label htmlFor="custom-code" className="block text-sm font-medium mb-1">Your Own Code</label>
            <div className="flex gap-2">
              <input
                id="custom-code"
                type="text"
                value={customCode}
                onChange={(e) => setCustomCode(e.target.value.toUpperCase())}
                placeholder="MYCODE"
                className="input min-w-0 sm:max-w-48"
                maxLength={20}
              />
              <button
                onClick={() => setCodeMutation.mutate(customCode)}
                disabled={!customCode || setCodeMutation.isPending}
                className="btn-secondary whitespace-nowrap"
              >
                {setCodeMutation.isPending ? 'Setting...' : 'Set Code'}
              </button>
            </div>
            {setCodeMutation.isError && (
              <p className="text-red-400 text-sm mt-1">Code is already taken</p>
            )}
          </div>
        </div>

        <section aria-labelledby="affiliate-customers" className="card p-4 sm:p-6 mb-8">
          <h2 id="affiliate-customers" className="text-lg sm:text-xl font-bold mb-1">Your Customers</h2>
          <p className="text-gray-400 text-sm mb-4">It counts the orders that gave you a commission.</p>
          {customers.length === 0 ? (
            <p className="text-gray-400 text-sm">No customers yet. The people who come with your link appear here</p>
          ) : isPhone ? (
            <ul className="space-y-3">
              {customers.map((one) => (
                <RowCard
                  key={one.id}
                  title={one.customer_name}
                  corner={one.created_at && <span className="text-xs text-gray-400">{formatDate(one.created_at)}</span>}
                  lines={[{ name: 'Orders', value: formatCount(one.total_purchases) }, { name: 'Gold Spent', value: one.total_gold_spent > 0 && <span className="text-wow-gold">{formatGold(one.total_gold_spent)}</span> }]}
                />
              ))}
            </ul>
          ) : (
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-gray-700 text-gray-400">
                  <th className="text-left py-2 pr-3 font-medium">Date</th>
                  <th className="text-left py-2 px-3 font-medium">Customer</th>
                  <th className="text-right py-2 px-3 font-medium">Orders</th>
                  <th className="text-right py-2 pl-3 font-medium">Gold Spent</th>
                </tr>
              </thead>
              <tbody>
                {customers.map((one) => (
                  <tr key={one.id} className="border-b border-gray-800 last:border-0">
                    <td className="py-2 pr-3 text-gray-400">{one.created_at ? formatDate(one.created_at) : '—'}</td>
                    <td className="py-2 px-3">{one.customer_name}</td>
                    <td className="py-2 px-3 text-right">{formatCount(one.total_purchases)}</td>
                    <td className="py-2 pl-3 text-right text-wow-gold">{one.total_gold_spent > 0 ? formatGold(one.total_gold_spent) : '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>

        {/* Info Card */}
        <div className="card p-4 sm:p-6">
          <h2 className="text-lg sm:text-xl font-bold mb-2">How Your Balance Works</h2>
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
