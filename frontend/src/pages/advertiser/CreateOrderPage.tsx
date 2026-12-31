import PageTitle from '../../components/PageTitle'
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
import { saleOf, salePrice } from '../../utils/price'
import { FailedQuery } from '../../components/ui/QueryError'
import { hasPermission, hasRole } from '../../services/api/auth'
import { whoGives } from '../../utils/permissions'
import type { Service, Bundle, CreateAdvertiserOrderData } from '../../services/api'

/** Nobody has said the region nor the faction yet: who receives the gold, and who can invite the customer in the game, depend on both. */
const EMPTY = {
  customer_discord_id: '',
  service_id: '',
  service_name: '',
  bundle_id: '',
  character_name: '',
  character_realm: '',
  character_class: '',
  faction: '' as CreateAdvertiserOrderData['faction'] | '',
  region: '' as CreateAdvertiserOrderData['region'] | '',
  total_gold: 0,
  notes: '',
}
const LABEL = 'block text-sm text-gray-400 mb-1', FIELD = 'w-full bg-gray-700 border border-gray-600 rounded px-3 py-2'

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

  const [createForm, setCreateForm] = useState(EMPTY)
  const [isAgreed, setIsAgreed] = useState(false)  // they wrote the gold, and it is not the one of the list
  // Whoever books an order for somebody else says each time who collects its gold
  const [wantsToCollect, setWantsToCollect] = useState(false)
  const [booked, setBooked] = useState<string | null>(null)

  const servicesQuery = useQuery({
    queryKey: ['services'],
    queryFn: () => servicesApi.list(),
    enabled: hasAccess,
  })

  const { data: salesData } = useQuery({
    queryKey: ['flashSales', 'active'],
    queryFn: () => marketingApi.getFlashSales(),
    enabled: hasAccess,
    staleTime: 60_000,
  })

  const bundlesQuery = useQuery({
    queryKey: ['bundles', createForm.region],
    queryFn: () => marketingApi.getBundles(createForm.region),
    enabled: hasAccess && !!createForm.region,
  })
  const bundlesData = bundlesQuery.data

  const { data: earningsData } = useQuery({
    queryKey: ['advertiser-earnings'],
    queryFn: () => advertiserApi.getEarnings(),
    enabled: hasAccess,
  })

  // What has no price in the region is not sold there. A raid is only sold in its runs, and the API refuses it here
  const everyService: Service[] = servicesQuery.data?.data || []
  const fullPrice = (service: Service): number => (createForm.region ? service[`price_${createForm.region}`] : 0)
  const services = everyService.filter((service) => !service.raid_max_players && fullPrice(service) > 0)
  // What their customer reads on the website and in Discord
  const priceOf = (service: Service): number => {
    const sale = saleOf(service, salesData?.data?.flash_sales ?? [])
    return sale ? salePrice(fullPrice(service), sale) : fullPrice(service)
  }
  const bundles: Bundle[] = (createForm.region && bundlesData?.data?.bundles || []).filter((bundle: Bundle) => bundle.price > 0)
  // The rate that the order will save. Until the API says it, no earnings are shown.
  const earnings = asAdmin ? undefined : earningsData?.data

  // Only whoever may collect somewhere is asked. In another place an admin collects it
  const collectsIn = earnings?.collects_in ?? []
  const theirs = collectsIn.find((one) => one.region === createForm.region && one.faction === createForm.faction)
  const collects = wantsToCollect && !!theirs
  const commission = Math.floor(createForm.total_gold * Math.round((earnings?.current_rate ?? 0) * 10_000) / 10_000)

  // The list is of another region, or somebody else bought the last one: the order must not keep its name and price.
  const bundle = bundles.find(({ id }) => id === createForm.bundle_id), service = services.find(({ id }) => id === createForm.service_id)
  const chosenIsGone = createForm.bundle_id ? !createForm.region || (!!bundlesData && !bundle) : !!createForm.service_id && !service
  useEffect(() => {
    if (!chosenIsGone) return
    const name = everyService.find(({ id }) => id === createForm.service_id)?.name ?? createForm.service_name.replace('[BUNDLE] ', '')
    if (createForm.region) toast.error(`${name} is not for sale in ${createForm.region.toUpperCase()}`)
    setCreateForm((form) => ({ ...form, service_id: '', bundle_id: '', service_name: '', total_gold: 0 }))
    setIsAgreed(false)
  }, [chosenIsGone]) // eslint-disable-line react-hooks/exhaustive-deps

  // Another region has another price. The one that they agreed with their customer stays
  const listed = bundle?.price ?? (service && priceOf(service))
  useEffect(() => {
    if (listed && !isAgreed) setCreateForm((form) => ({ ...form, total_gold: listed }))
  }, [listed, isAgreed, createForm.region])

  const choose = (value: string) => {
    const pack = bundles.find(({ id }) => value === `bundle:${id}`), one = services.find(({ id }) => id === value)
    setIsAgreed(false)
    setCreateForm({
      ...createForm, service_id: one?.id ?? '', bundle_id: pack?.id ?? '', service_name: pack ? `[BUNDLE] ${pack.name}` : '',
      total_gold: pack?.price ?? (one ? priceOf(one) : isAgreed ? createForm.total_gold : 0),
    })
  }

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
      setCreateForm(EMPTY)
      setIsAgreed(false)
      toast.success('Order created successfully!')
    },
    onError: (error: any) => {
      toast.error(apiReason(error, 'Failed to create order'))
      // The bundle may have ended or been sold out since the page was opened.
      if (error.response?.status === 400) queryClient.invalidateQueries({ queryKey: ['bundles'] })
      // And so may the sale of a service, or its price
      if ([400, 409].includes(error.response?.status)) for (const key of ['flashSales', 'services']) queryClient.invalidateQueries({ queryKey: [key] })
    },
  })

  const handleCreateOrder = (e: React.FormEvent) => {
    e.preventDefault()
    const { region, faction } = createForm
    if (!createForm.customer_discord_id || !createForm.character_name || !createForm.character_realm || !region || !faction || createForm.total_gold <= 0) {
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
      faction,
      region,
      total_gold: createForm.total_gold,
      expected_price: service && !isAgreed ? createForm.total_gold : undefined,
      advertiser_collects: collects || undefined,
      notes: createForm.notes || undefined,
    })
  }

  return (
    <div>
      <PageTitle className="mb-4" />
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
          <label htmlFor="book-customer" className={LABEL}>Customer Discord ID *</label>
          <input
            id="book-customer"
            type="text"
            value={createForm.customer_discord_id}
            onChange={(e) => setCreateForm({ ...createForm, customer_discord_id: e.target.value })}
            placeholder="123456789012345678"
            className={FIELD}
            required
          />
          <p className="text-xs text-gray-500 mt-1">Right-click user in Discord, Copy User ID</p>
        </div>

        {/* Before what they buy: its price is the one of the region */}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label htmlFor="book-region" className={LABEL}>Region *</label>
            <select
              id="book-region"
              value={createForm.region}
              onChange={(e) => setCreateForm({  // without the price of the region of before, until the one of this is read
                ...createForm, region: e.target.value as typeof createForm.region, total_gold: isAgreed ? createForm.total_gold : 0,
              })}
              className={FIELD}
              required
            >
              <option value="">Choose the region</option>
              <option value="eu">EU</option>
              <option value="us">US</option>
              <option value="kr">KR</option>
              <option value="tw">TW</option>
            </select>
          </div>
          <div>
            <label htmlFor="book-faction" className={LABEL}>Faction *</label>
            <select
              id="book-faction"
              value={createForm.faction}
              onChange={(e) => setCreateForm({ ...createForm, faction: e.target.value as typeof createForm.faction })}
              className={FIELD}
              required
            >
              <option value="">Choose the faction</option>
              <option value="horde">Horde</option>
              <option value="alliance">Alliance</option>
            </select>
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label htmlFor="book-service" className={LABEL}>Service or Bundle (optional)</label>
            <select
              id="book-service"
              value={createForm.bundle_id ? `bundle:${createForm.bundle_id}` : createForm.service_id}
              onChange={(e) => choose(e.target.value)}
              className={`${FIELD} disabled:opacity-60`}
              disabled={!createForm.region}
            >
              <option value="">{!createForm.region ? 'Choose the region first' : servicesQuery.isLoading ? 'Loading the services...' : 'Custom Order'}</option>
              {/* What they chose, until the bundles of another region are read */}
              {createForm.bundle_id && !bundle && (
                <option value={`bundle:${createForm.bundle_id}`}>{createForm.service_name.replace('[BUNDLE] ', '')}</option>
              )}
              {services.length > 0 && (
                <optgroup label="Services">
                  {services.map((one) => (
                    <option key={one.id} value={one.id}>{one.name} ({formatGold(priceOf(one))})</option>
                  ))}
                </optgroup>
              )}
              {bundles.length > 0 && (
                <optgroup label="Bundles">
                  {bundles.map((one) => (
                    <option key={one.id} value={`bundle:${one.id}`}>
                      {one.name} ({formatGold(one.price)})
                    </option>
                  ))}
                </optgroup>
              )}
            </select>
          </div>
          <div>
            <label htmlFor="book-custom" className={LABEL}>Custom Service Name</label>
            <input
              id="book-custom"
              type="text"
              value={createForm.service_name}
              onChange={(e) => setCreateForm({ ...createForm, service_name: e.target.value })}
              placeholder="e.g., Heroic Raid Clear"
              maxLength={200}
              className={FIELD}
              disabled={!!createForm.service_id || !!createForm.bundle_id}
            />
          </div>
        </div>

        {servicesQuery.isLoadingError && <FailedQuery query={servicesQuery} what="the services" />}
        {bundlesQuery.isLoadingError && <FailedQuery query={bundlesQuery} what="the bundles of this region" />}

        <div className="grid grid-cols-2 gap-4">
          <div>
            <label htmlFor="book-character" className={LABEL}>Character Name *</label>
            <input
              id="book-character"
              type="text"
              value={createForm.character_name}
              onChange={(e) => setCreateForm({ ...createForm, character_name: e.target.value })}
              className={FIELD}
              required
            />
          </div>
          <div>
            <label htmlFor="book-realm" className={LABEL}>Realm *</label>
            <input
              id="book-realm"
              type="text"
              value={createForm.character_realm}
              onChange={(e) => setCreateForm({ ...createForm, character_realm: e.target.value })}
              className={FIELD}
              required
            />
          </div>
        </div>

        <div>
          <label htmlFor="book-gold" className={LABEL}>Total Gold *</label>
          <input
            id="book-gold"
            type="number"
            value={createForm.total_gold || ''}
            onChange={(e) => { setIsAgreed(true); setCreateForm({ ...createForm, total_gold: parseInt(e.target.value) || 0 }) }}
            className={FIELD}
            min="1"
            required
          />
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
                  {!createForm.region || !createForm.faction ? 'Choose the region and the faction first.'
                    : !theirs ? `You cannot collect in ${regionAndFaction(createForm)}: an admin has to allow it.`
                    : commission > 0 ? `Your customer pays ${characterName(theirs)}. You keep ${formatGold(commission)} and hand over ${
                      formatGold(createForm.total_gold - commission)} to an admin within 24 hours. The order starts then.`
                      : `Your customer pays ${receiverName(theirs)}. You keep your commission and hand over the rest to an admin within 24 hours. The order starts then.`}
                </span>
              </span>
            </label>
          </fieldset>
        )}

        <div>
          <label htmlFor="book-notes" className={LABEL}>Notes (optional)</label>
          <textarea
            id="book-notes"
            value={createForm.notes}
            onChange={(e) => setCreateForm({ ...createForm, notes: e.target.value })}
            className="w-full bg-gray-700 border border-gray-600 rounded px-3 py-2 h-24"
            placeholder="Any additional details..."
          />
        </div>

        <div className="pt-2 flex flex-wrap items-center gap-x-4 gap-y-2">
          <button
            type="submit"
            disabled={createOrderMutation.isPending || cannotBook}
            className="bg-wow-gold text-black font-bold px-6 py-2 rounded hover:bg-yellow-500 disabled:opacity-50"
          >
            {createOrderMutation.isPending ? 'Booking...' : 'Book Order'}
          </button>
          {createForm.total_gold > 0 && earnings && (
            <span className="text-gray-400">
              Your commission: <span className="text-green-400 font-bold">{formatGold(commission)}</span> ({earnings.current_rate_display}, {earnings.current_tier})
            </span>
          )}
        </div>
      </form>
    </div>
  )
}

export default CreateOrderPage
