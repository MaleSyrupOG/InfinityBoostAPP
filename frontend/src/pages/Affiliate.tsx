import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { marketingApi, AffiliateProfile, AffiliateEarning, AffiliateTier } from '../services/api'
import { useAuth } from '../context/AuthContext'

function Affiliate() {
  const { isAuthenticated } = useAuth()
  const queryClient = useQueryClient()
  const [customCode, setCustomCode] = useState('')
  const [copied, setCopied] = useState(false)

  const { data: affiliateData, isLoading } = useQuery({
    queryKey: ['affiliate', 'me'],
    queryFn: () => marketingApi.getMyAffiliate(),
    enabled: isAuthenticated,
  })

  const { data: tiersData } = useQuery({
    queryKey: ['affiliate', 'tiers'],
    queryFn: () => marketingApi.getAffiliateTiers(),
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
  const recentEarnings = affiliateData?.data?.recent_earnings as AffiliateEarning[] | undefined
  const tiers = tiersData?.data?.tiers || []
  const enrolled = affiliateData?.data?.enrolled

  const copyLink = () => {
    if (affiliate) {
      const link = `${window.location.origin}${affiliate.referral_link}`
      navigator.clipboard.writeText(link)
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    }
  }

  const formatGold = (amount: number) => {
    if (amount >= 1000000) {
      return `${(amount / 1000000).toFixed(1)}M`
    } else if (amount >= 1000) {
      return `${(amount / 1000).toFixed(0)}K`
    }
    return amount.toLocaleString()
  }

  if (!isAuthenticated) {
    return (
      <div className="py-12">
        <div className="container mx-auto px-4 text-center">
          <div className="text-6xl mb-4">🤝</div>
          <h1 className="text-3xl font-bold mb-4">Affiliate Program</h1>
          <p className="text-gray-400 mb-6">
            Please log in to access the affiliate program.
          </p>
        </div>
      </div>
    )
  }

  if (isLoading) {
    return (
      <div className="py-12">
        <div className="container mx-auto px-4 text-center">
          <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-wow-gold mx-auto"></div>
        </div>
      </div>
    )
  }

  // Not enrolled - show signup
  if (!enrolled) {
    return (
      <div className="py-12">
        <div className="container mx-auto px-4 max-w-4xl">
          <div className="text-center mb-12">
            <div className="text-6xl mb-4">🤝</div>
            <h1 className="text-3xl font-bold mb-4">Join Our Affiliate Program</h1>
            <p className="text-gray-400 max-w-2xl mx-auto">
              Earn gold commissions by referring new customers. Share your unique link and earn up to 15% on every purchase!
            </p>
          </div>

          {/* Tiers Overview */}
          <div className="grid grid-cols-1 md:grid-cols-5 gap-4 mb-8">
            {tiers.map((tier: AffiliateTier) => (
              <div
                key={tier.tier}
                className="card p-4 text-center"
                style={{ borderColor: tier.color }}
              >
                <div className="text-2xl mb-2" style={{ color: tier.color }}>
                  {tier.tier === 'bronze' ? '🥉' :
                   tier.tier === 'silver' ? '🥈' :
                   tier.tier === 'gold' ? '🥇' :
                   tier.tier === 'platinum' ? '💎' : '👑'}
                </div>
                <h3 className="font-bold" style={{ color: tier.color }}>{tier.name}</h3>
                <p className="text-2xl font-bold text-wow-gold">{tier.commission_rate}%</p>
                <p className="text-xs text-gray-500 mt-1">commission</p>
              </div>
            ))}
          </div>

          {/* Benefits */}
          <div className="card p-6 mb-8">
            <h2 className="text-xl font-bold mb-4">Benefits</h2>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
              <div>
                <div className="text-3xl mb-2">💰</div>
                <h3 className="font-bold mb-1">Earn Commissions</h3>
                <p className="text-gray-400 text-sm">
                  Get 5-15% commission on every order from your referrals
                </p>
              </div>
              <div>
                <div className="text-3xl mb-2">📈</div>
                <h3 className="font-bold mb-1">Tier Upgrades</h3>
                <p className="text-gray-400 text-sm">
                  Earn more as you refer more customers
                </p>
              </div>
              <div>
                <div className="text-3xl mb-2">🎯</div>
                <h3 className="font-bold mb-1">Custom Links</h3>
                <p className="text-gray-400 text-sm">
                  Get your own vanity referral code
                </p>
              </div>
            </div>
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
    )
  }

  // Enrolled - show dashboard
  return (
    <div className="py-8 sm:py-12">
      <div className="container mx-auto px-4 max-w-6xl">
        <h1 className="text-3xl font-bold mb-8">Affiliate Dashboard</h1>

        {/* Stats Overview */}
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-8">
          <div className="card p-4">
            <p className="text-gray-500 text-sm">Current Tier</p>
            <p
              className="text-2xl font-bold"
              style={{ color: affiliate?.tier_info?.color }}
            >
              {affiliate?.tier_info?.name}
            </p>
            <p className="text-wow-gold text-sm">{affiliate?.tier_info?.commission_rate}% rate</p>
          </div>
          <div className="card p-4">
            <p className="text-gray-500 text-sm">Total Referrals</p>
            <p className="text-2xl font-bold">{affiliate?.total_referrals}</p>
            <p className="text-green-400 text-sm">{affiliate?.successful_referrals} converted</p>
          </div>
          <div className="card p-4">
            <p className="text-gray-500 text-sm">Total Earnings</p>
            <p className="text-2xl font-bold text-wow-gold">{formatGold(affiliate?.total_earnings || 0)}g</p>
            <p className="text-gray-500 text-sm">lifetime</p>
          </div>
          <div className="card p-4">
            <p className="text-gray-500 text-sm">Available Balance</p>
            <p className="text-2xl font-bold text-green-400">{formatGold(affiliate?.available_balance || 0)}g</p>
            <p className="text-gray-500 text-sm">pending payout</p>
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

        {/* Progress to Next Tier */}
        {affiliate?.next_tier && (
          <div className="card p-6 mb-8">
            <h2 className="text-xl font-bold mb-4">Progress to {affiliate.next_tier.name}</h2>
            <div className="space-y-4">
              <div>
                <div className="flex justify-between text-sm mb-1">
                  <span>Successful Referrals</span>
                  <span>{affiliate.successful_referrals} / {affiliate.next_tier.min_referrals}</span>
                </div>
                <div className="h-2 bg-gray-700 rounded-full overflow-hidden">
                  <div
                    className="h-full bg-wow-gold transition-all"
                    style={{
                      width: `${Math.min(100, (affiliate.successful_referrals / affiliate.next_tier.min_referrals) * 100)}%`
                    }}
                  />
                </div>
              </div>
              <div>
                <div className="flex justify-between text-sm mb-1">
                  <span>Gold Generated</span>
                  <span>{formatGold(affiliate.total_gold_generated)}g / {formatGold(affiliate.next_tier.min_total_gold)}g</span>
                </div>
                <div className="h-2 bg-gray-700 rounded-full overflow-hidden">
                  <div
                    className="h-full bg-wow-gold transition-all"
                    style={{
                      width: `${Math.min(100, (affiliate.total_gold_generated / affiliate.next_tier.min_total_gold) * 100)}%`
                    }}
                  />
                </div>
              </div>
            </div>
          </div>
        )}

        {/* Recent Earnings */}
        <div className="card p-6">
          <h2 className="text-xl font-bold mb-4">Recent Earnings</h2>
          {recentEarnings?.length ? (
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead>
                  <tr className="text-left text-gray-500 text-sm">
                    <th className="pb-2">Date</th>
                    <th className="pb-2">Order Value</th>
                    <th className="pb-2">Rate</th>
                    <th className="pb-2">Commission</th>
                    <th className="pb-2">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-700">
                  {recentEarnings.map((earning) => (
                    <tr key={earning.id}>
                      <td className="py-2">
                        {new Date(earning.created_at).toLocaleDateString()}
                      </td>
                      <td className="py-2 text-wow-gold">{formatGold(earning.order_gold)}g</td>
                      <td className="py-2">{earning.commission_rate}%</td>
                      <td className="py-2 text-green-400">+{formatGold(earning.commission_gold)}g</td>
                      <td className="py-2">
                        <span className={`px-2 py-0.5 rounded text-xs ${
                          earning.status === 'paid' ? 'bg-green-500/20 text-green-400' :
                          earning.status === 'approved' ? 'bg-blue-500/20 text-blue-400' :
                          'bg-yellow-500/20 text-yellow-400'
                        }`}>
                          {earning.status}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="text-gray-500 text-center py-8">
              No earnings yet. Share your link to start earning!
            </p>
          )}
        </div>
      </div>
    </div>
  )
}

export default Affiliate
