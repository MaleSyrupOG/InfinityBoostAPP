import { loginAndGoTo } from '../utils/discordLogin'
import { useEffect, useState } from 'react'
import { useLocation } from 'react-router'
import { useMutation } from '@tanstack/react-query'
import { toast } from 'sonner'
import { useAuth } from '../context/AuthContext'
import { categoryName, categoryOptions, ordersApi } from '../services/api'
import { useGoToOrder } from '../hooks/useGoToOrder'
import { useOrderId } from '../hooks/useOrderId'
import Choice, { FACTIONS, regionOptions, StillToChoose, type Faction } from '../components/Choice'
import InfinityLoader from '../components/InfinityLoader'
import type { Region } from '../types/region'
import { apiReason } from '../utils/apiError'

const EMPTY = {
  title: '',
  description: '',
  category: 'MYTHIC_PLUS',
  characterName: '',
  realm: '',
  faction: '' as Faction | '',
  budget: '',
}

const SEND = 'w-full py-4 rounded-xl font-bold text-lg transition-all duration-300 bg-gradient-to-r from-wow-gold to-yellow-500 text-black hover:from-yellow-400 hover:to-wow-gold disabled:opacity-50 disabled:cursor-not-allowed shadow-lg hover:shadow-wow-gold/25'

/** What somebody had written when they went to sign in. Only this tab keeps it, and only until they are back. */
const DRAFT = 'custom_order_draft'
function draft(): typeof EMPTY {
  try {
    return { ...EMPTY, ...JSON.parse(sessionStorage.getItem(DRAFT) ?? '{}') }
  } catch {
    return EMPTY
  }
}

interface CustomOrderFormProps {
  /** Null until they say it. */
  region: Region | null
  onRegionChange: (region: Region) => void
}

export default function CustomOrderForm({ region, onRegionChange }: CustomOrderFormProps) {
  const { isAuthenticated, isLoading, isUnread } = useAuth()
  const { pathname, search } = useLocation()
  const [customOrderForm, setCustomOrderForm] = useState(draft)
  useEffect(() => {
    if (isAuthenticated) sessionStorage.removeItem(DRAFT)
  }, [isAuthenticated])
  // The header has a button to sign in too, so it is kept as they leave the website, whichever they press
  useEffect(() => {
    if (isAuthenticated) return
    const keep = () => sessionStorage.setItem(DRAFT, JSON.stringify(customOrderForm))
    window.addEventListener('pagehide', keep)
    return () => window.removeEventListener('pagehide', keep)
  }, [isAuthenticated, customOrderForm])

  const askFor = useOrderId('custom')
  const goToOrder = useGoToOrder()
  const createCustomOrder = useMutation({
    mutationFn: (data: {
      service_id: null
      character_name: string
      character_realm: string
      faction: 'alliance' | 'horde'
      region: Region
      notes: string
    }) => askFor(data, (order_id) => ordersApi.create({ ...data, order_id })),
    onSuccess: (response) => goToOrder(response.data.order_number),
    onError: (error) => toast.error(apiReason(error, 'Failed to send your request. Please try again.')),
  })
  // Also until the page of the order is there: they do not order twice
  const customOrderSubmitting = createCustomOrder.isPending || createCustomOrder.isSuccess

  const handleCustomOrderSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    const { faction } = customOrderForm
    if (!isAuthenticated || !region || !faction) return

    const notes = `
🎯 CUSTOM ORDER REQUEST
━━━━━━━━━━━━━━━━━━━━━━━

📋 Title: ${customOrderForm.title}
📁 Category: ${customOrderForm.category === 'OTHER' ? 'Other' : categoryName(customOrderForm.category)}
💰 Budget: ${customOrderForm.budget || 'Not specified'}

📝 Request Details:
${customOrderForm.description}
    `.trim()

    createCustomOrder.mutate({
      service_id: null,
      character_name: customOrderForm.characterName || 'Not provided',
      character_realm: customOrderForm.realm || 'Not provided',
      faction,
      region,
      notes,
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

      {/* Form */}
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
              {categoryOptions().map(({ value, label }) => <option key={value} value={value}>{label}</option>)}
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

          <Choice id="custom-region" name="Region" options={regionOptions()} value={region ?? ''} onChange={onRegionChange} />
          <Choice id="custom-faction" name="Faction" options={FACTIONS} value={customOrderForm.faction} onChange={(faction) => setCustomOrderForm({ ...customOrderForm, faction })} />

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

        <div className="mb-4 empty:hidden">
          <StillToChoose names={!isAuthenticated ? [] : [!region && 'Region', !customOrderForm.faction && 'Faction']} />
        </div>

        {/* Submit Button. Until it is known who they are it only waits */}
        {!isAuthenticated && !isLoading && !isUnread ? (
          <button type="button" onClick={() => void loginAndGoTo(pathname + search)} className={SEND}>Login to Continue</button>
        ) : <button
          type="submit"
          disabled={!isAuthenticated || customOrderSubmitting || !customOrderForm.title || !customOrderForm.description || !region || !customOrderForm.faction}
          className={SEND}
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
        </button>}

        <p className="text-center text-xs text-gray-500 mt-4">
          Our team will review your request and contact you with a quote via Discord or email.
        </p>
      </form>
    </div>
  )
}
