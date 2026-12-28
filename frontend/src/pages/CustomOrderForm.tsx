import { loginWithDiscord } from '../utils/discordLogin'
import { useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { useNavigate } from 'react-router'
import { toast } from 'sonner'
import { useAuth } from '../context/AuthContext'
import { ordersApi } from '../services/api'
import { useOrderId } from '../hooks/useOrderId'
import RegionSelector from '../components/RegionSelector'
import InfinityLoader from '../components/InfinityLoader'
import type { Region } from '../types/region'
import { apiReason } from '../utils/apiError'

interface CustomOrderFormProps {
  selectedRegion: Region
  onRegionChange: (region: Region) => void
}

export default function CustomOrderForm({ selectedRegion, onRegionChange }: CustomOrderFormProps) {
  const { isAuthenticated } = useAuth()
  const navigate = useNavigate()

  const [customOrderForm, setCustomOrderForm] = useState({
    title: '',
    description: '',
    category: 'MYTHIC_PLUS',
    characterName: '',
    realm: '',
    faction: 'alliance' as 'alliance' | 'horde',
    budget: '',
  })
  const [customOrderSubmitting, setCustomOrderSubmitting] = useState(false)
  const [customOrderSuccess, setCustomOrderSuccess] = useState(false)

  const { orderId, orderMade } = useOrderId()
  const createCustomOrder = useMutation({
    mutationFn: (data: {
      service_id: null
      character_name: string
      character_realm: string
      faction: 'alliance' | 'horde'
      region: Region
      notes: string
      order_id?: string
    }) => ordersApi.create(data),
    onSuccess: () => {
      orderMade()
      setCustomOrderSuccess(true)
      setCustomOrderForm({
        title: '',
        description: '',
        category: 'MYTHIC_PLUS',
        characterName: '',
        realm: '',
        faction: 'alliance',
        budget: '',
      })
      setTimeout(() => {
        setCustomOrderSuccess(false)
        navigate('/dashboard')
      }, 2000)
    },
    onError: (error) => toast.error(apiReason(error, 'Failed to send your request. Please try again.')),
    onSettled: () => {
      setCustomOrderSubmitting(false)
    },
  })

  const handleCustomOrderSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    if (!isAuthenticated) return

    setCustomOrderSubmitting(true)
    const notes = `
🎯 CUSTOM ORDER REQUEST
━━━━━━━━━━━━━━━━━━━━━━━

📋 Title: ${customOrderForm.title}
📁 Category: ${customOrderForm.category}
💰 Budget: ${customOrderForm.budget || 'Not specified'}

📝 Request Details:
${customOrderForm.description}
    `.trim()

    createCustomOrder.mutate({
      service_id: null,
      character_name: customOrderForm.characterName || 'Not provided',
      character_realm: customOrderForm.realm || 'Not provided',
      faction: customOrderForm.faction,
      region: selectedRegion,
      notes,
      order_id: orderId,
    })
  }

  return (
    <div className="max-w-4xl mx-auto">
      {/* Hero Section */}
      <div className="text-center mb-8">
        <div className="inline-flex items-center justify-center w-20 h-20 rounded-full bg-gradient-to-br from-wow-gold/20 to-purple-600/20 border border-wow-gold/30 mb-4">
          <span className="text-4xl">✨</span>
        </div>
        <h2 className="text-2xl sm:text-3xl font-bold mb-3">
          Create Your <span className="text-wow-gold">Custom Order</span>
        </h2>
        <p className="text-gray-400 max-w-xl mx-auto">
          Can't find what you're looking for? Describe your needs and our team will create a personalized offer just for you!
        </p>
      </div>

      {/* Features */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 mb-8">
        <div className="bg-wow-card/50 border border-wow-accent/30 rounded-xl p-4 text-center">
          <div className="text-2xl mb-2">💬</div>
          <h3 className="font-semibold text-white mb-1">Personalized Quote</h3>
          <p className="text-xs text-gray-400">Get a custom price based on your specific needs</p>
        </div>
        <div className="bg-wow-card/50 border border-wow-accent/30 rounded-xl p-4 text-center">
          <div className="text-2xl mb-2">⚡</div>
          <h3 className="font-semibold text-white mb-1">Fast Response</h3>
          <p className="text-xs text-gray-400">Our team responds within minutes</p>
        </div>
        <div className="bg-wow-card/50 border border-wow-accent/30 rounded-xl p-4 text-center">
          <div className="text-2xl mb-2">🛡️</div>
          <h3 className="font-semibold text-white mb-1">Safe & Secure</h3>
          <p className="text-xs text-gray-400">Same guarantees as all our services</p>
        </div>
      </div>

      {/* Form */}
      {!isAuthenticated ? (
        <div className="bg-gradient-to-br from-wow-card to-wow-accent/20 border border-wow-gold/20 rounded-2xl p-8 text-center">
          <div className="text-5xl mb-4">🔐</div>
          <h3 className="text-xl font-bold mb-2">Login Required</h3>
          <p className="text-gray-400 mb-4">Please login to create a custom order</p>
          <button
            onClick={loginWithDiscord}
            className="btn-primary px-8 py-3"
          >
            Login to Continue
          </button>
        </div>
      ) : customOrderSuccess ? (
        <div className="bg-gradient-to-br from-green-900/30 to-wow-card border border-green-500/30 rounded-2xl p-8 text-center">
          <div className="text-5xl mb-4">🎉</div>
          <h3 className="text-xl font-bold text-green-400 mb-2">Order Submitted!</h3>
          <p className="text-gray-400">Redirecting you to your dashboard...</p>
        </div>
      ) : (
        <form onSubmit={handleCustomOrderSubmit} className="bg-gradient-to-br from-wow-card to-wow-accent/10 border border-wow-accent/30 rounded-2xl p-6 sm:p-8">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-6 mb-6">
            {/* Order Title */}
            <div className="sm:col-span-2">
              <label className="block text-sm font-medium text-gray-300 mb-2">
                What do you need? *
              </label>
              <input
                type="text"
                value={customOrderForm.title}
                onChange={(e) => setCustomOrderForm({ ...customOrderForm, title: e.target.value })}
                placeholder="e.g., Mythic +20 weekly run, Specific achievement..."
                className="input w-full"
                required
              />
            </div>

            {/* Category */}
            <div>
              <label className="block text-sm font-medium text-gray-300 mb-2">
                Category
              </label>
              <select
                value={customOrderForm.category}
                onChange={(e) => setCustomOrderForm({ ...customOrderForm, category: e.target.value })}
                className="select w-full"
              >
                <option value="MYTHIC_PLUS">Mythic+</option>
                <option value="RAID">Raids</option>
                <option value="PVP">PvP</option>
                <option value="LEVELING">Leveling</option>
                <option value="ACHIEVEMENT">Achievements</option>
                <option value="OTHER">Other</option>
              </select>
            </div>

            {/* Budget */}
            <div>
              <label className="block text-sm font-medium text-gray-300 mb-2">
                Your Budget (Gold)
              </label>
              <input
                type="text"
                value={customOrderForm.budget}
                onChange={(e) => setCustomOrderForm({ ...customOrderForm, budget: e.target.value })}
                placeholder="e.g., 500K, 1M, Flexible..."
                className="input w-full"
              />
            </div>

            {/* Character Name */}
            <div>
              <label className="block text-sm font-medium text-gray-300 mb-2">
                Character Name
              </label>
              <input
                type="text"
                value={customOrderForm.characterName}
                onChange={(e) => setCustomOrderForm({ ...customOrderForm, characterName: e.target.value })}
                placeholder="Your character name"
                className="input w-full"
              />
            </div>

            {/* Realm */}
            <div>
              <label className="block text-sm font-medium text-gray-300 mb-2">
                Realm
              </label>
              <input
                type="text"
                value={customOrderForm.realm}
                onChange={(e) => setCustomOrderForm({ ...customOrderForm, realm: e.target.value })}
                placeholder="Your realm"
                className="input w-full"
              />
            </div>

            {/* Faction */}
            <div className="sm:col-span-2">
              <label className="block text-sm font-medium text-gray-300 mb-2">
                Faction
              </label>
              <div className="flex gap-4">
                <button
                  type="button"
                  onClick={() => setCustomOrderForm({ ...customOrderForm, faction: 'alliance' })}
                  className={`flex-1 py-3 px-4 rounded-xl font-medium transition-all duration-200 flex items-center justify-center gap-2 ${
                    customOrderForm.faction === 'alliance'
                      ? 'bg-wow-alliance text-white ring-2 ring-wow-alliance ring-offset-2 ring-offset-wow-card'
                      : 'bg-wow-accent/50 text-gray-300 hover:bg-wow-accent'
                  }`}
                >
                  <span className="text-xl">🦁</span>
                  Alliance
                </button>
                <button
                  type="button"
                  onClick={() => setCustomOrderForm({ ...customOrderForm, faction: 'horde' })}
                  className={`flex-1 py-3 px-4 rounded-xl font-medium transition-all duration-200 flex items-center justify-center gap-2 ${
                    customOrderForm.faction === 'horde'
                      ? 'bg-wow-horde text-white ring-2 ring-wow-horde ring-offset-2 ring-offset-wow-card'
                      : 'bg-wow-accent/50 text-gray-300 hover:bg-wow-accent'
                  }`}
                >
                  <span className="text-xl">🐺</span>
                  Horde
                </button>
              </div>
            </div>

            {/* Description */}
            <div className="sm:col-span-2">
              <label className="block text-sm font-medium text-gray-300 mb-2">
                Describe your request in detail *
              </label>
              <textarea
                value={customOrderForm.description}
                onChange={(e) => setCustomOrderForm({ ...customOrderForm, description: e.target.value })}
                placeholder="Tell us exactly what you need. Include any specific requirements, timing preferences, or questions you have..."
                className="input w-full min-h-[120px] resize-y"
                required
              />
            </div>
          </div>

          {/* Region Selection */}
          <div className="flex items-center justify-between mb-6 p-4 bg-black/20 rounded-xl">
            <div>
              <span className="text-sm text-gray-400">Selected Region:</span>
              <span className="ml-2 font-semibold text-white">{selectedRegion.toUpperCase()}</span>
            </div>
            <RegionSelector value={selectedRegion} onChange={onRegionChange} size="sm" />
          </div>

          {/* Submit Button */}
          <button
            type="submit"
            disabled={customOrderSubmitting || !customOrderForm.title || !customOrderForm.description}
            className="w-full py-4 rounded-xl font-bold text-lg transition-all duration-300 bg-gradient-to-r from-wow-gold to-yellow-500 text-black hover:from-yellow-400 hover:to-wow-gold disabled:opacity-50 disabled:cursor-not-allowed shadow-lg hover:shadow-wow-gold/25"
          >
            {customOrderSubmitting ? (
              <span className="flex items-center justify-center gap-2">
                <InfinityLoader size="sm" color="gold" />
                Submitting...
              </span>
            ) : (
              <span className="flex items-center justify-center gap-2">
                <span>✨</span>
                Submit Custom Order
              </span>
            )}
          </button>

          <p className="text-center text-xs text-gray-500 mt-4">
            Our team will review your request and contact you with a quote via Discord or email.
          </p>
        </form>
      )}
    </div>
  )
}
