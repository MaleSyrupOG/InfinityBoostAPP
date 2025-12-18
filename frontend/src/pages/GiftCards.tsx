import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { marketingApi, GiftCardDenomination, GiftCard } from '../services/api'
import { useAuth } from '../context/AuthContext'

function GiftCards() {
  const { isAuthenticated } = useAuth()
  const queryClient = useQueryClient()
  const [selectedDenom, setSelectedDenom] = useState<GiftCardDenomination | null>(null)
  const [redeemCode, setRedeemCode] = useState('')
  const [checkCode, setCheckCode] = useState('')
  const [purchaseForm, setPurchaseForm] = useState({
    recipient_email: '',
    recipient_name: '',
    gift_message: '',
  })
  const [activeTab, setActiveTab] = useState<'buy' | 'redeem' | 'my'>('buy')

  const { data: denomData } = useQuery({
    queryKey: ['giftCards', 'denominations'],
    queryFn: () => marketingApi.getGiftCardDenominations(),
  })

  const { data: myCardsData, isLoading: cardsLoading } = useQuery({
    queryKey: ['giftCards', 'my'],
    queryFn: () => marketingApi.getMyGiftCards(),
    enabled: isAuthenticated,
  })

  const purchaseMutation = useMutation({
    mutationFn: (data: { value: number; recipient_email?: string; recipient_name?: string; gift_message?: string }) =>
      marketingApi.purchaseGiftCard(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['giftCards'] })
      setSelectedDenom(null)
      setPurchaseForm({ recipient_email: '', recipient_name: '', gift_message: '' })
    },
  })

  const redeemMutation = useMutation({
    mutationFn: (code: string) => marketingApi.redeemGiftCard(code),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['giftCards'] })
      queryClient.invalidateQueries({ queryKey: ['gamification'] })
      setRedeemCode('')
    },
  })

  const checkBalanceMutation = useMutation({
    mutationFn: (code: string) => marketingApi.checkGiftCardBalance(code),
  })

  const denominations = denomData?.data?.denominations || []
  const myCards = myCardsData?.data?.gift_cards || []

  const formatGold = (amount: number) => {
    return amount.toLocaleString()
  }

  const handlePurchase = () => {
    if (!selectedDenom) return
    purchaseMutation.mutate({
      value: selectedDenom.value,
      ...purchaseForm,
    })
  }

  return (
    <div className="py-8 sm:py-12">
      <div className="container mx-auto px-4 max-w-4xl">
        {/* Header */}
        <div className="text-center mb-8">
          <div className="text-6xl mb-4">🎁</div>
          <h1 className="text-3xl font-bold mb-3">Gift Cards</h1>
          <p className="text-gray-400">
            Purchase store credit for yourself or gift to friends.
          </p>
        </div>

        {/* Tabs */}
        <div className="flex justify-center mb-8">
          <div className="inline-flex bg-gray-800 rounded-lg p-1">
            <button
              onClick={() => setActiveTab('buy')}
              className={`px-4 py-2 rounded-lg transition-colors ${
                activeTab === 'buy' ? 'bg-wow-gold text-black' : 'text-gray-400 hover:text-white'
              }`}
            >
              Buy Gift Card
            </button>
            <button
              onClick={() => setActiveTab('redeem')}
              className={`px-4 py-2 rounded-lg transition-colors ${
                activeTab === 'redeem' ? 'bg-wow-gold text-black' : 'text-gray-400 hover:text-white'
              }`}
            >
              Redeem Code
            </button>
            {isAuthenticated && (
              <button
                onClick={() => setActiveTab('my')}
                className={`px-4 py-2 rounded-lg transition-colors ${
                  activeTab === 'my' ? 'bg-wow-gold text-black' : 'text-gray-400 hover:text-white'
                }`}
              >
                My Cards
              </button>
            )}
          </div>
        </div>

        {/* Buy Tab */}
        {activeTab === 'buy' && (
          <div>
            {/* Denominations */}
            <div className="grid grid-cols-2 md:grid-cols-3 gap-4 mb-8">
              {denominations.map((denom: GiftCardDenomination) => (
                <button
                  key={denom.value}
                  onClick={() => setSelectedDenom(denom)}
                  className={`card p-4 text-center transition-all ${
                    selectedDenom?.value === denom.value
                      ? 'border-wow-gold ring-2 ring-wow-gold'
                      : 'hover:border-gray-600'
                  }`}
                >
                  <p className="text-2xl font-bold text-wow-gold mb-1">
                    {formatGold(denom.value)}g
                  </p>
                  {denom.bonus > 0 && (
                    <p className="text-green-400 text-sm font-medium">
                      +{formatGold(denom.bonus)}g bonus!
                    </p>
                  )}
                </button>
              ))}
            </div>

            {/* Purchase Form */}
            {selectedDenom && (
              <div className="card p-6">
                <h3 className="font-bold text-lg mb-4">Gift Card Details</h3>
                <div className="space-y-4">
                  <div className="bg-gray-800 rounded-lg p-4">
                    <div className="flex justify-between items-center">
                      <span>Gift Card Value:</span>
                      <span className="text-wow-gold font-bold">
                        {formatGold(selectedDenom.value + selectedDenom.bonus)}g
                        {selectedDenom.bonus > 0 && (
                          <span className="text-green-400 text-sm ml-2">
                            (includes {formatGold(selectedDenom.bonus)}g bonus)
                          </span>
                        )}
                      </span>
                    </div>
                  </div>

                  <div>
                    <label className="block text-sm text-gray-400 mb-1">
                      Recipient Name (optional)
                    </label>
                    <input
                      type="text"
                      value={purchaseForm.recipient_name}
                      onChange={(e) => setPurchaseForm(p => ({ ...p, recipient_name: e.target.value }))}
                      placeholder="Friend's name"
                      className="input w-full"
                    />
                  </div>

                  <div>
                    <label className="block text-sm text-gray-400 mb-1">
                      Recipient Email (optional)
                    </label>
                    <input
                      type="email"
                      value={purchaseForm.recipient_email}
                      onChange={(e) => setPurchaseForm(p => ({ ...p, recipient_email: e.target.value }))}
                      placeholder="friend@example.com"
                      className="input w-full"
                    />
                  </div>

                  <div>
                    <label className="block text-sm text-gray-400 mb-1">
                      Gift Message (optional)
                    </label>
                    <textarea
                      value={purchaseForm.gift_message}
                      onChange={(e) => setPurchaseForm(p => ({ ...p, gift_message: e.target.value }))}
                      placeholder="Happy birthday! Enjoy your boost!"
                      className="input w-full h-24 resize-none"
                    />
                  </div>

                  <button
                    onClick={handlePurchase}
                    disabled={purchaseMutation.isPending || !isAuthenticated}
                    className="btn-primary w-full py-3"
                  >
                    {!isAuthenticated
                      ? 'Log in to Purchase'
                      : purchaseMutation.isPending
                      ? 'Processing...'
                      : `Purchase for ${formatGold(selectedDenom.value)}g`}
                  </button>

                  {purchaseMutation.isSuccess && (
                    <div className="bg-green-500/20 border border-green-500 rounded-lg p-4 text-center">
                      <p className="text-green-400 font-bold">Gift Card Purchased!</p>
                      <p className="text-sm text-gray-400 mt-1">
                        Code: <span className="font-mono text-white">{purchaseMutation.data?.data?.code}</span>
                      </p>
                    </div>
                  )}
                </div>
              </div>
            )}
          </div>
        )}

        {/* Redeem Tab */}
        {activeTab === 'redeem' && (
          <div className="max-w-md mx-auto">
            <div className="card p-6">
              <h3 className="font-bold text-lg mb-4">Redeem a Gift Card</h3>

              {/* Check Balance */}
              <div className="mb-6">
                <label className="block text-sm text-gray-400 mb-1">
                  Check Balance
                </label>
                <div className="flex gap-2">
                  <input
                    type="text"
                    value={checkCode}
                    onChange={(e) => setCheckCode(e.target.value.toUpperCase())}
                    placeholder="GIFT-XXXXXXXXXXXX"
                    className="input flex-1 font-mono"
                  />
                  <button
                    onClick={() => checkBalanceMutation.mutate(checkCode)}
                    disabled={!checkCode || checkBalanceMutation.isPending}
                    className="btn-secondary"
                  >
                    Check
                  </button>
                </div>
                {checkBalanceMutation.data && (
                  <div className="mt-2 p-3 bg-gray-800 rounded-lg">
                    <p className="text-sm">
                      Balance: <span className="text-wow-gold font-bold">
                        {formatGold(checkBalanceMutation.data.data.current_balance)}g
                      </span>
                    </p>
                    {checkBalanceMutation.data.data.redeemed && (
                      <p className="text-xs text-gray-500">Already redeemed</p>
                    )}
                  </div>
                )}
              </div>

              {/* Redeem */}
              <div className="border-t border-gray-700 pt-6">
                <label className="block text-sm text-gray-400 mb-1">
                  Redeem to Store Credit
                </label>
                <div className="flex gap-2">
                  <input
                    type="text"
                    value={redeemCode}
                    onChange={(e) => setRedeemCode(e.target.value.toUpperCase())}
                    placeholder="GIFT-XXXXXXXXXXXX"
                    className="input flex-1 font-mono"
                  />
                  <button
                    onClick={() => redeemMutation.mutate(redeemCode)}
                    disabled={!redeemCode || redeemMutation.isPending || !isAuthenticated}
                    className="btn-primary"
                  >
                    Redeem
                  </button>
                </div>

                {!isAuthenticated && (
                  <p className="text-yellow-400 text-sm mt-2">
                    Please log in to redeem gift cards.
                  </p>
                )}

                {redeemMutation.isSuccess && (
                  <div className="mt-3 bg-green-500/20 border border-green-500 rounded-lg p-3">
                    <p className="text-green-400">
                      {formatGold(redeemMutation.data.data.value_added)}g added to your store credit!
                    </p>
                  </div>
                )}

                {redeemMutation.isError && (
                  <p className="text-red-400 text-sm mt-2">
                    {(redeemMutation.error as any)?.response?.data?.detail || 'Failed to redeem code'}
                  </p>
                )}
              </div>
            </div>
          </div>
        )}

        {/* My Cards Tab */}
        {activeTab === 'my' && isAuthenticated && (
          <div>
            {cardsLoading ? (
              <div className="text-center py-8">
                <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-wow-gold mx-auto"></div>
              </div>
            ) : myCards.length === 0 ? (
              <div className="text-center py-8">
                <p className="text-gray-500">You haven't purchased or redeemed any gift cards yet.</p>
              </div>
            ) : (
              <div className="space-y-4">
                {myCards.map((card: GiftCard) => (
                  <div key={card.id} className="card p-4">
                    <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
                      <div>
                        <p className="font-mono text-lg">{card.code}</p>
                        <p className="text-sm text-gray-500">
                          {card.is_mine ? 'Purchased' : 'Redeemed'} on{' '}
                          {new Date(card.created_at).toLocaleDateString()}
                        </p>
                      </div>
                      <div className="text-right">
                        <p className="text-wow-gold font-bold">
                          {card.redeemed
                            ? `${formatGold(card.initial_value)}g redeemed`
                            : `${formatGold(card.current_balance)}g remaining`}
                        </p>
                        {card.expires_at && (
                          <p className="text-xs text-gray-500">
                            Expires: {new Date(card.expires_at).toLocaleDateString()}
                          </p>
                        )}
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  )
}

export default GiftCards
