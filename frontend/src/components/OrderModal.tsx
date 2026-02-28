import { useState, useEffect } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { Service, ordersApi, marketingApi, CreateOrderData } from '../services/api'
import { getStoredReferralCode } from '../hooks/useReferral'
import { useAuth } from '../context/AuthContext'
import type { Region } from '../types/region'
import { getRegionPrice } from '../types/region'

interface OrderModalProps {
  service: Service
  region: Region
  isOpen: boolean
  onClose: () => void
}

function OrderModal({ service, region, isOpen, onClose }: OrderModalProps) {
  const { isAuthenticated } = useAuth()
  const [formData, setFormData] = useState({
    character_name: '',
    character_realm: '',
    character_class: '',
    faction: 'alliance' as 'alliance' | 'horde',
    notes: '',
    referral_code: '',
  })
  const [orderNumber, setOrderNumber] = useState<string | null>(null)
  const [useAffiliateBalance, setUseAffiliateBalance] = useState(false)

  // Fetch affiliate balance for authenticated users
  const { data: affiliateBalanceData } = useQuery({
    queryKey: ['affiliate-balance'],
    queryFn: () => marketingApi.getAffiliateBalance(),
    enabled: isAuthenticated && isOpen,
  })

  const affiliateBalance = affiliateBalanceData?.data?.balance || 0
  const hasAffiliateBalance = affiliateBalanceData?.data?.has_balance || false

  // Pre-fill referral code from localStorage if available
  useEffect(() => {
    const storedCode = getStoredReferralCode()
    if (storedCode) {
      setFormData(prev => ({ ...prev, referral_code: storedCode }))
    }
  }, [])

  // Reset affiliate balance toggle when modal closes
  useEffect(() => {
    if (!isOpen) {
      setUseAffiliateBalance(false)
    }
  }, [isOpen])

  const createOrder = useMutation({
    mutationFn: (data: CreateOrderData) => ordersApi.create(data),
    onSuccess: (response) => {
      setOrderNumber(response.data.order_number)
    },
  })

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    createOrder.mutate({
      service_id: service.id,
      character_name: formData.character_name,
      character_realm: formData.character_realm,
      character_class: formData.character_class || undefined,
      faction: formData.faction,
      region: region,
      notes: formData.notes || undefined,
      referral_code: formData.referral_code || undefined,
      use_affiliate_balance: useAffiliateBalance,
    })
  }

  const formatGold = (amount: number) => {
    return amount.toLocaleString()
  }

  const basePrice = getRegionPrice(service, region)

  // Calculate discount and final price
  const discountAmount = useAffiliateBalance ? Math.min(affiliateBalance, basePrice) : 0
  const finalPrice = basePrice - discountAmount

  if (!isOpen) return null

  return (
    <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-3 sm:p-4">
      <div className="bg-wow-card rounded-lg max-w-md w-full max-h-[90vh] overflow-y-auto">
        <div className="p-4 sm:p-6">
          {orderNumber ? (
            // Success State
            <div className="text-center">
              <div className="text-5xl sm:text-6xl mb-4">✅</div>
              <h2 className="text-xl sm:text-2xl font-bold mb-2">Order Created!</h2>
              <p className="text-sm sm:text-base text-gray-400 mb-4">
                Your order number is:
              </p>
              <div className="bg-wow-accent text-wow-gold text-xl sm:text-2xl font-bold py-3 px-4 sm:px-6 rounded mb-6">
                {orderNumber}
              </div>
              <div className="text-left bg-gray-800 rounded p-3 sm:p-4 mb-6">
                <h3 className="font-bold mb-2 text-sm sm:text-base">Next Steps:</h3>
                <ol className="list-decimal list-inside text-gray-300 space-y-2 text-sm sm:text-base">
                  <li>Join our Discord server</li>
                  <li>A staff member will contact you</li>
                  <li>Trade <span className="text-wow-gold">{formatGold(finalPrice)}g</span> to our character</li>
                  <li>Your boost will begin!</li>
                </ol>
                {discountAmount > 0 && (
                  <div className="mt-3 pt-3 border-t border-gray-700 text-green-400 text-sm">
                    Affiliate balance discount applied: -{formatGold(discountAmount)}g
                  </div>
                )}
              </div>
              <button onClick={onClose} className="btn-primary w-full">
                Close
              </button>
            </div>
          ) : (
            // Order Form
            <>
              <div className="flex items-center justify-between mb-4 sm:mb-6">
                <h2 className="text-lg sm:text-xl font-bold">Place Order</h2>
                <button
                  onClick={onClose}
                  className="text-gray-400 hover:text-white p-1"
                >
                  ✕
                </button>
              </div>

              {/* Service Summary */}
              <div className="bg-wow-accent rounded p-3 sm:p-4 mb-4 sm:mb-6">
                <h3 className="font-bold text-sm sm:text-base">{service.name}</h3>
                <p className="text-xs sm:text-sm text-gray-400">{service.description}</p>
                <div className="mt-2">
                  {discountAmount > 0 ? (
                    <div className="flex items-center gap-2">
                      <span className="text-gray-500 line-through text-sm">{formatGold(basePrice)}g</span>
                      <span className="text-wow-gold text-lg sm:text-xl font-bold">{formatGold(finalPrice)}g</span>
                      <span className="text-green-400 text-xs bg-green-500/20 px-2 py-0.5 rounded">
                        -{formatGold(discountAmount)}g
                      </span>
                    </div>
                  ) : (
                    <div className="text-wow-gold text-lg sm:text-xl font-bold">
                      {formatGold(basePrice)}g ({region.toUpperCase()})
                    </div>
                  )}
                </div>
              </div>

              {/* Affiliate Balance Discount Option */}
              {hasAffiliateBalance && isAuthenticated && (
                <div className="bg-green-500/10 border border-green-500/30 rounded-lg p-3 sm:p-4 mb-4">
                  <div className="flex items-center justify-between">
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="text-green-400 font-medium text-sm sm:text-base">Use Affiliate Balance</span>
                        <span className="text-xs bg-green-500/20 text-green-400 px-2 py-0.5 rounded">
                          {formatGold(affiliateBalance)}g available
                        </span>
                      </div>
                      <p className="text-xs text-gray-400 mt-1">
                        Apply your affiliate earnings as a discount
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => setUseAffiliateBalance(!useAffiliateBalance)}
                      className={`relative w-12 h-6 rounded-full transition-colors duration-200 flex-shrink-0 ${
                        useAffiliateBalance ? 'bg-green-500' : 'bg-gray-700'
                      }`}
                    >
                      <span
                        className={`pointer-events-none absolute top-1 w-4 h-4 rounded-full bg-white shadow-md transition-transform duration-200 ${
                          useAffiliateBalance ? 'translate-x-7' : 'translate-x-1'
                        }`}
                      />
                    </button>
                  </div>
                  {useAffiliateBalance && discountAmount > 0 && (
                    <div className="mt-2 pt-2 border-t border-green-500/20 text-sm">
                      <div className="flex justify-between text-gray-400">
                        <span>Original price:</span>
                        <span>{formatGold(basePrice)}g</span>
                      </div>
                      <div className="flex justify-between text-green-400">
                        <span>Discount:</span>
                        <span>-{formatGold(discountAmount)}g</span>
                      </div>
                      <div className="flex justify-between font-bold text-wow-gold mt-1">
                        <span>You pay:</span>
                        <span>{formatGold(finalPrice)}g</span>
                      </div>
                    </div>
                  )}
                </div>
              )}

              <form onSubmit={handleSubmit} className="space-y-4">
                <div>
                  <label className="block text-sm font-medium mb-1">
                    Character Name *
                  </label>
                  <input
                    type="text"
                    required
                    className="input"
                    value={formData.character_name}
                    onChange={(e) =>
                      setFormData({ ...formData, character_name: e.target.value })
                    }
                    placeholder="Your character name"
                  />
                </div>

                <div>
                  <label className="block text-sm font-medium mb-1">
                    Realm *
                  </label>
                  <input
                    type="text"
                    required
                    className="input"
                    value={formData.character_realm}
                    onChange={(e) =>
                      setFormData({ ...formData, character_realm: e.target.value })
                    }
                    placeholder="e.g., Illidan, Ragnaros"
                  />
                </div>

                <div>
                  <label className="block text-sm font-medium mb-1">
                    Class (Optional)
                  </label>
                  <select
                    className="select"
                    value={formData.character_class}
                    onChange={(e) =>
                      setFormData({ ...formData, character_class: e.target.value })
                    }
                  >
                    <option value="">Select class...</option>
                    <option value="warrior">Warrior</option>
                    <option value="paladin">Paladin</option>
                    <option value="hunter">Hunter</option>
                    <option value="rogue">Rogue</option>
                    <option value="priest">Priest</option>
                    <option value="shaman">Shaman</option>
                    <option value="mage">Mage</option>
                    <option value="warlock">Warlock</option>
                    <option value="monk">Monk</option>
                    <option value="druid">Druid</option>
                    <option value="demon_hunter">Demon Hunter</option>
                    <option value="death_knight">Death Knight</option>
                    <option value="evoker">Evoker</option>
                  </select>
                </div>

                <div>
                  <label className="block text-sm font-medium mb-1">
                    Faction *
                  </label>
                  <div className="flex space-x-4">
                    <label className="flex items-center space-x-2 cursor-pointer">
                      <input
                        type="radio"
                        name="faction"
                        value="alliance"
                        checked={formData.faction === 'alliance'}
                        onChange={() =>
                          setFormData({ ...formData, faction: 'alliance' })
                        }
                        className="accent-wow-alliance"
                      />
                      <span className="text-blue-400">Alliance</span>
                    </label>
                    <label className="flex items-center space-x-2 cursor-pointer">
                      <input
                        type="radio"
                        name="faction"
                        value="horde"
                        checked={formData.faction === 'horde'}
                        onChange={() =>
                          setFormData({ ...formData, faction: 'horde' })
                        }
                        className="accent-red-500"
                      />
                      <span className="text-red-400">Horde</span>
                    </label>
                  </div>
                </div>

                <div>
                  <label className="block text-sm font-medium mb-1">
                    Additional Notes
                  </label>
                  <textarea
                    className="input min-h-[80px]"
                    value={formData.notes}
                    onChange={(e) =>
                      setFormData({ ...formData, notes: e.target.value })
                    }
                    placeholder="Any special requests or information..."
                  />
                </div>

                <div>
                  <label className="block text-sm font-medium mb-1">
                    Referral Code (Optional)
                  </label>
                  <input
                    type="text"
                    className="input"
                    value={formData.referral_code}
                    onChange={(e) =>
                      setFormData({ ...formData, referral_code: e.target.value.toUpperCase() })
                    }
                    placeholder="Enter referral code if you have one"
                    maxLength={20}
                  />
                  <p className="text-xs text-gray-500 mt-1">
                    Got a referral code from a friend? Enter it here!
                  </p>
                </div>

                {createOrder.isError && (
                  <div className="bg-red-500/20 border border-red-500 rounded p-3 text-red-400">
                    Failed to create order. Please try again.
                  </div>
                )}

                <div className="flex space-x-3 pt-4">
                  <button
                    type="button"
                    onClick={onClose}
                    className="btn-secondary flex-1"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={createOrder.isPending}
                    className="btn-primary flex-1"
                  >
                    {createOrder.isPending ? 'Creating...' : `Order for ${formatGold(finalPrice)}g`}
                  </button>
                </div>
              </form>
            </>
          )}
        </div>
      </div>
    </div>
  )
}

export default OrderModal
