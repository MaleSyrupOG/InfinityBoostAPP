import { formatGold, receiverName, regionAndFaction } from '../../utils/format'
import { characterName } from '../../utils/handOver'
import { useEffect, useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router'
import { toast } from 'sonner'
import { advertiserApi, servicesApi, marketingApi } from '../../services/api'
import { useAuth } from '../../context/AuthContext'
import { useOrderId } from '../../hooks/useOrderId'
import { parseDiscordRoles } from '../../utils/discord'
import { apiReason } from '../../utils/apiError'
import { hasPermission, hasRole } from '../../services/api/auth'
import { whoGives } from '../../utils/permissions'
import type { Service, Bundle, CreateAdvertiserOrderData } from '../../services/api'
import { SEO } from '../../components/SEO'

function CreateOrderPage() {
  const { isAuthenticated, user } = useAuth()
  const queryClient = useQueryClient()

  const hasAccess = isAuthenticated && (
    hasRole(user, 'advertiser') || hasRole(user, 'admin') ||
    parseDiscordRoles(user?.discord_roles).includes(import.meta.env.VITE_ADVERTISER_ROLE_ID)
  )

  // An admin who is no advertiser books for the platform: with the permission of the orders, and nobody earns a commission.
  const asAdmin = hasRole(user, 'admin') && !hasRole(user, 'advertiser')
  const cannotBook = asAdmin && !hasPermission(user, 'MANAGE_ORDERS')

  const [createForm, setCreateForm] = useState({
    customer_discord_id: '',
    service_id: '',
    service_name: '',
    bundle_id: '',
    character_name: '',
    character_realm: '',
    character_class: '',
    faction: 'horde' as 'alliance' | 'horde',
    region: 'eu' as 'eu' | 'us' | 'kr' | 'tw',
    total_gold: 0,
    notes: '',
  })
  // Whoever books an order for somebody else says each time who collects its gold
  const [wantsToCollect, setWantsToCollect] = useState(false)
  const [booked, setBooked] = useState<string | null>(null)

  const { data: servicesData } = useQuery({
    queryKey: ['services'],
    queryFn: () => servicesApi.list(),
    enabled: hasAccess,
  })

  const { data: bundlesData } = useQuery({
    queryKey: ['bundles', createForm.region],
    queryFn: () => marketingApi.getBundles(createForm.region),
    enabled: hasAccess,
  })

  const { data: earningsData } = useQuery({
    queryKey: ['advertiser-earnings'],
    queryFn: () => advertiserApi.getEarnings(),
    enabled: hasAccess,
  })

  // A raid is only sold in its runs, and the API refuses it here
  const services: Service[] = (servicesData?.data || []).filter((service: Service) => !service.raid_max_players)
  // One without a price in the region is not sold there, and the API refuses it.
  const bundles: Bundle[] = (bundlesData?.data?.bundles || []).filter((bundle: Bundle) => bundle.price > 0)
  // The rate that the order will save. Until the API says it, no earnings are shown.
  const earnings = asAdmin ? undefined : earningsData?.data

  // Only whoever may collect somewhere is asked. In another place an admin collects it
  const collectsIn = earnings?.collects_in ?? []
  const theirs = collectsIn.find((one) => one.region === createForm.region && one.faction === createForm.faction)
  const collects = wantsToCollect && !!theirs
  const commission = Math.floor(createForm.total_gold * Math.round((earnings?.current_rate ?? 0) * 10_000) / 10_000)

  // The list is of another region, or somebody else bought the last one: the order must not keep its name and price.
  const chosenIsGone = !!createForm.bundle_id && !!bundlesData && !bundles.some((bundle) => bundle.id === createForm.bundle_id)
  useEffect(() => {
    if (!chosenIsGone) return
    toast.error(`${createForm.service_name.replace('[BUNDLE] ', '')} is not for sale in ${createForm.region.toUpperCase()}`)
    setCreateForm((form) => ({ ...form, bundle_id: '', service_name: '', total_gold: 0 }))
  }, [chosenIsGone]) // eslint-disable-line react-hooks/exhaustive-deps

  const { customer_discord_id: customer, service_id, bundle_id } = createForm
  const askFor = useOrderId(`advertiser/${customer}/${service_id || bundle_id || 'custom'}`)
  const createOrderMutation = useMutation({
    mutationFn: (data: CreateAdvertiserOrderData) => askFor(data, (order_id) => advertiserApi.createOrder({ ...data, order_id })),
    onSuccess: ({ data }) => {
      setBooked(data.order_number)
      setWantsToCollect(false)
      queryClient.invalidateQueries({ queryKey: ['advertiser-orders'] })
      queryClient.invalidateQueries({ queryKey: ['advertiser-earnings'] })
      queryClient.invalidateQueries({ queryKey: ['bundles'] })
      setCreateForm({
        customer_discord_id: '',
        service_id: '',
        service_name: '',
        bundle_id: '',
        character_name: '',
        character_realm: '',
        character_class: '',
        faction: 'horde',
        region: 'eu',
        total_gold: 0,
        notes: '',
      })
      toast.success('Order created successfully!')
    },
    onError: (error: any) => {
      toast.error(apiReason(error, 'Failed to create order'))
      // The bundle may have ended or been sold out since the page was opened.
      if (error.response?.status === 400) queryClient.invalidateQueries({ queryKey: ['bundles'] })
    },
  })

  const handleCreateOrder = (e: React.FormEvent) => {
    e.preventDefault()
    if (!createForm.customer_discord_id || !createForm.character_name || !createForm.character_realm || createForm.total_gold <= 0) {
      toast.error('Please fill in all required fields')
      return
    }
    setBooked(null)
    createOrderMutation.mutate({
      customer_discord_id: createForm.customer_discord_id,
      service_id: createForm.service_id || undefined,
      service_name: createForm.service_name || undefined,
      bundle_id: createForm.bundle_id || undefined,
      character_name: createForm.character_name,
      character_realm: createForm.character_realm,
      character_class: createForm.character_class || undefined,
      faction: createForm.faction,
      region: createForm.region,
      total_gold: createForm.total_gold,
      advertiser_collects: collects || undefined,
      notes: createForm.notes || undefined,
    })
  }

  return (
    <div>
      <SEO title="Create Order" description="Create a new order for a customer." keywords="advertiser, create order" noIndex />
      <h2 className="text-xl font-bold mb-4">Book Order for Customer</h2>
      {asAdmin && (
        <p className={`text-sm mb-4 ${cannotBook ? 'text-red-400' : 'text-gray-400'}`}>
          {cannotBook ? `You don't have permission to manage the orders. ${whoGives('MANAGE_ORDERS')}`
            : 'You book it as an admin, so nobody earns a commission.'}
        </p>
      )}
      {booked && (
        <p role="status" className="text-sm mb-4 text-green-400">
          Order <Link to={`/lookup?order=${booked}`} className="font-mono text-wow-gold hover:underline">{booked}</Link> was created. Open it to see
          how it goes.
        </p>
      )}
      <form onSubmit={handleCreateOrder} className="space-y-4 max-w-2xl">
        <div>
          <label className="block text-sm text-gray-400 mb-1">Customer Discord ID *</label>
          <input
            type="text"
            value={createForm.customer_discord_id}
            onChange={(e) => setCreateForm({ ...createForm, customer_discord_id: e.target.value })}
            placeholder="123456789012345678"
            className="w-full bg-gray-700 border border-gray-600 rounded px-3 py-2"
            required
          />
          <p className="text-xs text-gray-500 mt-1">Right-click user in Discord, Copy User ID</p>
        </div>

        <div className="grid grid-cols-2 gap-4">
          <div>
            <label className="block text-sm text-gray-400 mb-1">Service or Bundle (optional)</label>
            <select
              value={createForm.bundle_id ? `bundle:${createForm.bundle_id}` : createForm.service_id}
              onChange={(e) => {
                const value = e.target.value
                if (value.startsWith('bundle:')) {
                  const bundleId = value.replace('bundle:', '')
                  const bundle = bundles.find(b => b.id === bundleId)
                  if (bundle) {
                    setCreateForm({
                      ...createForm,
                      service_id: '',
                      service_name: `[BUNDLE] ${bundle.name}`,
                      bundle_id: bundle.id,
                      total_gold: bundle.price,
                    })
                  }
                } else {
                  setCreateForm({ ...createForm, service_id: value, service_name: '', bundle_id: '' })
                }
              }}
              className="w-full bg-gray-700 border border-gray-600 rounded px-3 py-2"
            >
              <option value="">Custom Order</option>
              {services.length > 0 && (
                <optgroup label="Services">
                  {services.map((service) => (
                    <option key={service.id} value={service.id}>{service.name}</option>
                  ))}
                </optgroup>
              )}
              {bundles.length > 0 && (
                <optgroup label="Bundles">
                  {bundles.map((bundle) => (
                    <option key={bundle.id} value={`bundle:${bundle.id}`}>
                      {bundle.name} ({formatGold(bundle.price)})
                    </option>
                  ))}
                </optgroup>
              )}
            </select>
          </div>
          <div>
            <label className="block text-sm text-gray-400 mb-1">Custom Service Name</label>
            <input
              type="text"
              value={createForm.service_name}
              onChange={(e) => setCreateForm({ ...createForm, service_name: e.target.value })}
              placeholder="e.g., Heroic Raid Clear"
              maxLength={200}
              className="w-full bg-gray-700 border border-gray-600 rounded px-3 py-2"
              disabled={!!createForm.service_id || !!createForm.bundle_id}
            />
          </div>
        </div>

        <div className="grid grid-cols-2 gap-4">
          <div>
            <label className="block text-sm text-gray-400 mb-1">Character Name *</label>
            <input
              type="text"
              value={createForm.character_name}
              onChange={(e) => setCreateForm({ ...createForm, character_name: e.target.value })}
              className="w-full bg-gray-700 border border-gray-600 rounded px-3 py-2"
              required
            />
          </div>
          <div>
            <label className="block text-sm text-gray-400 mb-1">Realm *</label>
            <input
              type="text"
              value={createForm.character_realm}
              onChange={(e) => setCreateForm({ ...createForm, character_realm: e.target.value })}
              className="w-full bg-gray-700 border border-gray-600 rounded px-3 py-2"
              required
            />
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <div>
            <label className="block text-sm text-gray-400 mb-1">Region</label>
            <select
              value={createForm.region}
              onChange={(e) => setCreateForm({ ...createForm, region: e.target.value as any })}
              className="w-full bg-gray-700 border border-gray-600 rounded px-3 py-2"
            >
              <option value="eu">EU</option>
              <option value="us">US</option>
              <option value="kr">KR</option>
              <option value="tw">TW</option>
            </select>
          </div>
          <div>
            <label className="block text-sm text-gray-400 mb-1">Faction</label>
            <select
              value={createForm.faction}
              onChange={(e) => setCreateForm({ ...createForm, faction: e.target.value as any })}
              className="w-full bg-gray-700 border border-gray-600 rounded px-3 py-2"
            >
              <option value="horde">Horde</option>
              <option value="alliance">Alliance</option>
            </select>
          </div>
          <div>
            <label className="block text-sm text-gray-400 mb-1">Total Gold *</label>
            <input
              type="number"
              value={createForm.total_gold}
              onChange={(e) => setCreateForm({ ...createForm, total_gold: parseInt(e.target.value) || 0 })}
              className="w-full bg-gray-700 border border-gray-600 rounded px-3 py-2"
              min="1"
              required
            />
          </div>
        </div>

        {collectsIn.length > 0 && (
          <fieldset className="space-y-2">
            <legend className="block text-sm text-gray-400 mb-1">Who collects the gold?</legend>
            <label className="flex items-start gap-3 bg-gray-700/50 border border-gray-600 rounded p-3 cursor-pointer">
              <input
                type="radio" name="collects" className="mt-1 accent-wow-gold" checked={!collects} onChange={() => setWantsToCollect(false)}
              />
              <span className="min-w-0 text-sm">
                <span className="block font-medium text-white">An admin</span>
                <span className="block text-gray-400">
                  Your customer pays a character of the platform. Your commission{commission > 0 && ` of ${formatGold(commission)}`} is paid to you
                  when the order is completed.
                </span>
              </span>
            </label>
            <label className={`flex items-start gap-3 bg-gray-700/50 border border-gray-600 rounded p-3 ${theirs ? 'cursor-pointer' : 'opacity-60'}`}>
              <input
                type="radio" name="collects" className="mt-1 accent-wow-gold" checked={collects} disabled={!theirs}
                onChange={() => setWantsToCollect(true)}
              />
              <span className="min-w-0 text-sm break-words">
                <span className="block font-medium text-white">Me</span>
                <span className="block text-gray-400">
                  {!theirs ? `You cannot collect in ${regionAndFaction(createForm)}: an admin has to allow it.`
                    : commission > 0 ? `Your customer pays ${characterName(theirs)}. You keep ${formatGold(commission)} and hand over ${
                      formatGold(createForm.total_gold - commission)} to an admin within 24 hours. The order starts then.`
                      : `Your customer pays ${receiverName(theirs)}. You keep your commission and hand over the rest to an admin within 24 hours. The order starts then.`}
                </span>
              </span>
            </label>
          </fieldset>
        )}

        <div>
          <label className="block text-sm text-gray-400 mb-1">Notes (optional)</label>
          <textarea
            value={createForm.notes}
            onChange={(e) => setCreateForm({ ...createForm, notes: e.target.value })}
            className="w-full bg-gray-700 border border-gray-600 rounded px-3 py-2 h-24"
            placeholder="Any additional details..."
          />
        </div>

        <div className="pt-2">
          <button
            type="submit"
            disabled={createOrderMutation.isPending || cannotBook}
            className="bg-wow-gold text-black font-bold px-6 py-2 rounded hover:bg-yellow-500 disabled:opacity-50"
          >
            {createOrderMutation.isPending ? 'Creating...' : 'Create Order'}
          </button>
          {createForm.total_gold > 0 && earnings && (
            <span className="ml-4 text-gray-400">
              Your earnings: <span className="text-green-400 font-bold">
                {formatGold(Math.floor(createForm.total_gold * Math.round(earnings.current_rate * 10_000) / 10_000))}
              </span> ({earnings.current_rate_display}, {earnings.current_tier})
            </span>
          )}
        </div>
      </form>
    </div>
  )
}

export default CreateOrderPage
