import { loginAndGoTo } from '../utils/discordLogin'
import { useEffect, useState, type ChangeEvent } from 'react'
import { useLocation } from 'react-router'
import { useMutation } from '@tanstack/react-query'
import { toast } from 'sonner'
import { useAuth } from '../context/AuthContext'
import { categoryName, categoryOptions, ordersApi } from '../services/api'
import { useGoToOrder } from '../hooks/useGoToOrder'
import { useOrderId } from '../hooks/useOrderId'
import Choice, { FACTIONS, regionOptions, StillToChoose, type Faction } from '../components/Choice'
import { DiscordIcon } from '../components/JoinDiscord'
import Field from '../components/ui/Field'
import type { Region } from '../types/region'
import { apiReason } from '../utils/apiError'
import { categoryIcon } from '../utils/categories'

const EMPTY = {
  title: '',
  description: '',
  category: '',
  characterName: '',
  realm: '',
  faction: '' as Faction | '',
  budget: '',
}

const SEND = 'btn-primary w-full py-4 text-lg inline-flex items-center justify-center gap-2'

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

  const left = [
    !customOrderForm.title && 'What You Need', !customOrderForm.category && 'Category', !region && 'Region', !customOrderForm.faction && 'Faction',
    !customOrderForm.description && 'Details',
  ].filter((name) => name !== false)
  const write = (name: 'title' | 'category' | 'budget' | 'characterName' | 'realm' | 'description') => ({
    value: customOrderForm[name],
    onChange: ({ target }: ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => setCustomOrderForm({ ...customOrderForm, [name]: target.value }),
  })
  const Icon = categoryIcon('custom_order')

  const handleCustomOrderSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    const { faction } = customOrderForm
    if (!isAuthenticated || !region || !faction || left.length > 0) return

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
      <div className="text-center mb-8">
        <div className="inline-flex items-center justify-center w-16 h-16 rounded-full bg-wow-accent mb-4">
          <Icon className="w-7 h-7 text-wow-gold" aria-hidden="true" />
        </div>
        <h2 className="text-2xl sm:text-3xl font-bold mb-3 text-balance">Create Your Custom Order</h2>
        <p className="text-gray-400 max-w-xl mx-auto">
          If what you want is not in the list, describe it here. An admin reads it and gives you a price in your Discord ticket.
        </p>
      </div>

      <form onSubmit={handleCustomOrderSubmit} className="card p-6 sm:p-8">
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-6 mb-6">
          <div className="sm:col-span-2">
            <Field label="What You Need" required>
              {(control) => <input {...control} {...write('title')} type="text" placeholder="e.g., One +20 key each week" className="input" />}
            </Field>
          </div>
          <Field label="Category" required>
            {(control) => (
              <select {...control} {...write('category')} className="select">
                <option value="">Choose a category</option>
                {categoryOptions().map(({ value, label }) => <option key={value} value={value}>{label}</option>)}
                <option value="OTHER">Other</option>
              </select>
            )}
          </Field>
          <Field label="Your Budget in Gold" optional>
            {(control) => <input {...control} {...write('budget')} type="text" placeholder="e.g., 500K, 1M, Flexible..." className="input" />}
          </Field>
          <Field label="Character Name" optional>
            {(control) => <input {...control} {...write('characterName')} type="text" placeholder="Your character name" className="input" />}
          </Field>
          <Field label="Realm" optional>
            {(control) => <input {...control} {...write('realm')} type="text" placeholder="Your realm" className="input" />}
          </Field>

          <Choice id="custom-region" name="Region" options={regionOptions()} value={region ?? ''} onChange={onRegionChange} />
          <Choice id="custom-faction" name="Faction" options={FACTIONS} value={customOrderForm.faction} onChange={(faction) => setCustomOrderForm({ ...customOrderForm, faction })} />

          <div className="sm:col-span-2">
            <Field label="Details" required>
              {(control) => (
                <textarea
                  {...control} {...write('description')} className="input min-h-[120px] resize-y"
                  placeholder="Tell us exactly what you need. Include any specific requirements, timing preferences, or questions you have..."
                />
              )}
            </Field>
          </div>
        </div>

        {/* Until it is known who they are the button only waits, and who is not signed in can sign in at any moment */}
        <div className="mb-4 empty:hidden"><StillToChoose names={isAuthenticated ? left : []} /></div>
        {!isAuthenticated && !isLoading && !isUnread ? (
          <button type="button" onClick={() => void loginAndGoTo(pathname + search)} className={SEND}><DiscordIcon /> Sign In to Order</button>
        ) : (
          <button type="submit" disabled={!isAuthenticated || customOrderSubmitting || left.length > 0} className={SEND}>
            {customOrderSubmitting ? 'Submitting...' : 'Submit Custom Order'}
          </button>
        )}
      </form>
    </div>
  )
}
