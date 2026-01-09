import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { marketingApi, AffiliateProfile } from '../services/api'
import { useAuth } from '../context/AuthContext'
import { SEO } from '../components/SEO'

const affiliateSEO = (
  <SEO
    title="Affiliate Program | Earn Gold Referring WoW Players"
    description="Join Infinity Boost's affiliate program and earn gold commissions by referring new customers. Share your unique link and earn on every WoW boost purchase."
    keywords="WoW affiliate program, earn WoW gold, referral program, boost affiliate, WoW gold commission, refer friends WoW, boost referral rewards"
  />
)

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
      <>
        {affiliateSEO}
        <div className="py-12">
          <div className="container mx-auto px-4 text-center">
            <div className="text-6xl mb-4">🤝</div>
            <h1 className="text-3xl font-bold mb-4">Affiliate Program</h1>
            <p className="text-gray-400 mb-6">
              Please log in to access the affiliate program.
            </p>
          </div>
        </div>
      </>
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
      <>
        {affiliateSEO}
        <div className="py-12">
          <div className="container mx-auto px-4 max-w-4xl">
            <div className="text-center mb-12">
              <div className="text-6xl mb-4">🤝</div>
              <h1 className="text-3xl font-bold mb-4">Join Our Affiliate Program</h1>
            <p className="text-gray-400 max-w-2xl mx-auto">
              Earn gold commissions by referring new customers. Share your unique link and earn on every purchase!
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
                  Receive commission for each successful referral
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
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mb-8">
          <div className="card p-6 text-center">
            <p className="text-gray-500 text-sm mb-1">Successful Referrals</p>
            <p className="text-4xl font-bold text-wow-gold">{affiliate?.successful_referrals || 0}</p>
          </div>
          <div className="card p-6 text-center">
            <p className="text-gray-500 text-sm mb-1">Total Earnings</p>
            <p className="text-4xl font-bold text-green-400">{formatGold(affiliate?.total_earnings || 0)}g</p>
          </div>
          <div className="card p-6 text-center">
            <p className="text-gray-500 text-sm mb-1">Available for Discounts</p>
            <p className="text-4xl font-bold text-blue-400">{formatGold(affiliate?.available_balance || 0)}g</p>
            <p className="text-gray-500 text-xs mt-1">Use at checkout</p>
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

        {/* Info Card */}
        <div className="card p-6 bg-gradient-to-r from-blue-500/10 to-purple-500/10">
          <h2 className="text-xl font-bold mb-2">How Your Balance Works</h2>
          <p className="text-gray-400">
            When friends use your referral link and complete orders, you earn commission that's added to your balance.
            Use your balance as a discount when ordering any service at checkout!
          </p>
        </div>
        </div>
      </div>
    </>
  )
}

export default Affiliate
