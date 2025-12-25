import { useState, useEffect } from 'react'
import { useMutation } from '@tanstack/react-query'
import { Service, ordersApi, CreateOrderData } from '../services/api'
import { getStoredReferralCode } from '../hooks/useReferral'

interface OrderModalProps {
  service: Service
  region: 'eu' | 'us'
  isOpen: boolean
  onClose: () => void
}

function OrderModal({ service, region, isOpen, onClose }: OrderModalProps) {
  const [formData, setFormData] = useState({
    character_name: '',
    character_realm: '',
    character_class: '',
    faction: 'alliance' as 'alliance' | 'horde',
    notes: '',
    referral_code: '',
  })
  const [orderNumber, setOrderNumber] = useState<string | null>(null)

  // Pre-fill referral code from localStorage if available
  useEffect(() => {
    const storedCode = getStoredReferralCode()
    if (storedCode) {
      setFormData(prev => ({ ...prev, referral_code: storedCode }))
    }
  }, [])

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
    })
  }

  const formatGold = (amount: number) => {
    return amount.toLocaleString()
  }

  const price = region === 'eu' ? service.price_eu : service.price_us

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
                  <li>Trade <span className="text-wow-gold">{formatGold(price)}g</span> to our character</li>
                  <li>Your boost will begin!</li>
                </ol>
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
                <div className="mt-2 text-wow-gold text-lg sm:text-xl font-bold">
                  {formatGold(price)}g ({region.toUpperCase()})
                </div>
              </div>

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
                    {createOrder.isPending ? 'Creating...' : 'Place Order'}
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
