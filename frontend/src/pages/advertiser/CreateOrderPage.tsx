import PageTitle from '../../components/PageTitle'
import { counted, formatGold, goldColor, receiverName, regionAndFaction } from '../../utils/format'
import { characterName } from '../../utils/handOver'
import { useEffect, useRef, useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router'
import { toast } from 'sonner'
import { advertiserApi, servicesApi, marketingApi } from '../../services/api'
import { useAuth } from '../../context/AuthContext'
import { useOrderId } from '../../hooks/useOrderId'
import { DISCORD_ID, parseDiscordRoles } from '../../utils/discord'
import { apiReason } from '../../utils/apiError'
import { saleOf, salePrice } from '../../utils/price'
import Choice, { FACTIONS, regionOptions, StillToChoose } from '../../components/Choice'
import Field from '../../components/ui/Field'
import { FailedQuery } from '../../components/ui/QueryError'
import { ROUTES } from '../../constants/routes'
import { hasPermission, hasRole } from '../../services/api/auth'
import { whoGives } from '../../utils/permissions'
import { CUSTOM_ORDER } from '../../utils/status'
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
/** What the menu gives the API for a bundle, before its name. */
const BUNDLE = '[BUNDLE] '
const COLLECTOR = 'flex items-start gap-3 bg-midnight-deep border border-midnight-purple/30 rounded-lg p-3'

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
  const [hasLeftId, setHasLeftId] = useState(false)  // until then they are still writing it
  const notice = useRef<HTMLDivElement>(null)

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
    const name = everyService.find(({ id }) => id === createForm.service_id)?.name ?? createForm.service_name.replace(BUNDLE, '')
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
      ...createForm, service_id: one?.id ?? '', bundle_id: pack?.id ?? '', service_name: pack ? BUNDLE + pack.name : '',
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
      setHasLeftId(false)
    },
    onError: (error: any) => {
      // The bundle may have ended or been sold out since the page was opened.
      if (error.response?.status === 400) queryClient.invalidateQueries({ queryKey: ['bundles'] })
      // And so may the sale of a service, or its price
      if ([400, 409].includes(error.response?.status)) for (const key of ['flashSales', 'services']) queryClient.invalidateQueries({ queryKey: [key] })
    },
  })

  // The form is empty again, and its button is at the end of it: what was booked is said at the top of the page
  useEffect(() => {
    if (!booked) return
    const main = notice.current!.closest('main')
    if (main) main.scrollTop = 0
    notice.current!.focus({ preventScroll: true })
  }, [booked])

  const isIdRight = DISCORD_ID.test(customer.trim())
  // How one is written is under the box already
  const whyNot = /^\d*$/.test(customer.trim()) ? `This one has ${counted(customer.trim().length, 'digit')}` : 'It can only have digits'
  const left = [
    !isIdRight && 'Customer Discord ID', !createForm.region && 'Region', !createForm.faction && 'Faction', !createForm.character_name && 'Character Name',
    !createForm.character_realm && 'Realm', createForm.total_gold <= 0 && 'Total',
  ].filter((name) => name !== false)
  /** The menu says Custom Order, and nothing else says what it is. */
  const isCustom = !!createForm.region && !servicesQuery.isLoading && !service_id && !bundle_id

  const handleCreateOrder = (e: React.FormEvent) => {
    e.preventDefault()
    const { region, faction } = createForm
    if (left.length > 0 || !region || !faction) return
    setBooked(null)
    createOrderMutation.mutate({
      customer_discord_id: customer.trim(),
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
    <div className="space-y-6 max-w-2xl">
      <PageTitle />
      {asAdmin && (
        <p className={`text-sm ${cannotBook ? 'text-red-400' : 'text-gray-400'}`}>
          {cannotBook ? `You don't have permission to manage the orders. ${whoGives('MANAGE_ORDERS')}`
            : 'You book it as an admin, so nobody earns a commission.'}
        </p>
      )}
      {/* It takes the focus of the button, so it is read aloud too */}
      <div ref={notice} role="status" tabIndex={-1} className="outline-none empty:hidden">
        {booked && (
          <p className="rounded-lg border border-green-500/30 bg-green-500/10 p-4 text-gray-200">
            Order <Link to={ROUTES.order(booked)} className="font-mono text-wow-gold hover:underline">{booked}</Link> is booked. Now your customer has to pay it.
          </p>
        )}
      </div>
      <form onSubmit={handleCreateOrder} noValidate className="card p-4 sm:p-6 space-y-4">
        <Field
          label="Customer Discord ID" required error={hasLeftId && customer.trim() && !isIdRight ? whyNot : undefined}
          hint={'In Discord, right-click the person and choose Copy User ID. If it is not there, turn on Developer Mode in User Settings > Advanced. '
            + 'Your customer has to be in our server, and the ID has 17 to 20 digits.'}
        >
          {(control) => (
            <input
              {...control} type="text" inputMode="numeric" value={createForm.customer_discord_id} placeholder="e.g., 123456789012345678" className="input"
              onChange={(e) => setCreateForm({ ...createForm, customer_discord_id: e.target.value })} onBlur={() => setHasLeftId(true)}
            />
          )}
        </Field>

        {/* Before what they buy: its price is the one of the region. On a tablet the menu leaves no room for the four regions in a half */}
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <Choice
            id="book-region" name="Region" options={regionOptions()} value={createForm.region}
            onChange={(region) => setCreateForm({  // without the price of the region of before, until the one of this is read
              ...createForm, region, total_gold: isAgreed ? createForm.total_gold : 0,
            })}
          />
          <Choice id="book-faction" name="Faction" options={FACTIONS} value={createForm.faction} onChange={(faction) => setCreateForm({ ...createForm, faction })} />
        </div>

        <Field label="Service or Bundle" optional>
          {(control) => (
            <select
              {...control} value={createForm.bundle_id ? `bundle:${createForm.bundle_id}` : createForm.service_id} onChange={(e) => choose(e.target.value)}
              className="select disabled:opacity-60" disabled={!createForm.region}
            >
              <option value="">{!createForm.region ? 'Choose the region first' : servicesQuery.isLoading ? 'Loading the services...' : CUSTOM_ORDER}</option>
              {/* What they chose, until the bundles of another region are read */}
              {createForm.bundle_id && !bundle && (
                <option value={`bundle:${createForm.bundle_id}`}>{createForm.service_name.replace(BUNDLE, '')}</option>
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
          )}
        </Field>
        {isCustom && (
          <Field label="Custom Service Name" optional>
            {(control) => (
              <input
                {...control} type="text" value={createForm.service_name} onChange={(e) => setCreateForm({ ...createForm, service_name: e.target.value })}
                placeholder="e.g., Mythic+ 10, Arena 2v2" maxLength={200} className="input"
              />
            )}
          </Field>
        )}

        {servicesQuery.isLoadingError && <FailedQuery query={servicesQuery} what="the services" />}
        {bundlesQuery.isLoadingError && <FailedQuery query={bundlesQuery} what="the bundles of this region" />}

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <Field label="Character Name" required>
            {(control) => (
              <input {...control} type="text" value={createForm.character_name} onChange={(e) => setCreateForm({ ...createForm, character_name: e.target.value })} className="input" />
            )}
          </Field>
          <Field label="Realm" required>
            {(control) => (
              <input
                {...control} type="text" value={createForm.character_realm} onChange={(e) => setCreateForm({ ...createForm, character_realm: e.target.value })}
                placeholder="e.g., Illidan, Ragnaros" className="input"
              />
            )}
          </Field>
        </div>

        <Field label="Total" required>
          {(control) => (
            <input
              {...control} type="number" value={createForm.total_gold || ''} min="1" className="input"
              onChange={(e) => { setIsAgreed(true); setCreateForm({ ...createForm, total_gold: parseInt(e.target.value) || 0 }) }}
            />
          )}
        </Field>

        {collectsIn.length > 0 && (
          <fieldset className="space-y-2">
            <legend className="block text-sm font-medium mb-1">Who collects the gold?</legend>
            <label className={`${COLLECTOR} cursor-pointer`}>
              <input type="radio" name="collects" className="mt-1" checked={!collects} onChange={() => setWantsToCollect(false)} />
              <span className="min-w-0 text-sm">
                <span className="block font-medium text-white">An admin</span>
                <span className="block text-gray-400">
                  Your customer pays a character of the platform. Your commission{commission > 0 && ` of ${formatGold(commission)}`} is paid to you
                  when the order is completed.
                </span>
              </span>
            </label>
            <label className={`${COLLECTOR} ${theirs ? 'cursor-pointer' : 'opacity-60'}`}>
              <input type="radio" name="collects" className="mt-1" checked={collects} disabled={!theirs} onChange={() => setWantsToCollect(true)} />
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

        <Field label="Notes" optional>
          {(control) => (
            <textarea
              {...control} value={createForm.notes} onChange={(e) => setCreateForm({ ...createForm, notes: e.target.value })} className="input h-24"
              placeholder="Any additional details..."
            />
          )}
        </Field>

        {createOrderMutation.isError && (
          <p role="alert" className="bg-red-500/20 border border-red-500 rounded p-3 text-red-400 text-sm break-words">{apiReason(createOrderMutation.error, 'Failed to book the order')}</p>
        )}
        <StillToChoose id="book-left" names={left} />
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <button
            type="submit" disabled={createOrderMutation.isPending || cannotBook || left.length > 0} aria-describedby={left.length > 0 ? 'book-left' : undefined}
            className="btn-primary max-sm:w-full"
          >
            {createOrderMutation.isPending ? 'Booking...' : 'Book Order'}
          </button>
          {createForm.total_gold > 0 && earnings && (
            <span className="text-gray-400">
              Your commission: <span className={`font-bold ${goldColor(commission)}`}>{formatGold(commission)}</span> ({earnings.current_rate_display}, {earnings.current_tier})
            </span>
          )}
        </div>
      </form>
    </div>
  )
}

export default CreateOrderPage
