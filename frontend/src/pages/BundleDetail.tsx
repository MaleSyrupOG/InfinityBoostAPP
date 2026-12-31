import { counted, formatDate, formatGold } from '../utils/format'
import { useParams, useSearchParams } from 'react-router'
import { useQuery, useMutation } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import { marketingApi, ordersApi } from '../services/api'
import { customerApi } from '../services/api/customer'
import { useAuth } from '../context/AuthContext'
import { useGoToOrder } from '../hooks/useGoToOrder'
import { useOrderId } from '../hooks/useOrderId'
import { useRegion } from '../hooks/useRegion'
import { ROUTES } from '../constants/routes'
import { apiReason, isNotThere } from '../utils/apiError'
import { bundleSaving, savingText } from '../utils/bundlePrice'
import { loginAndGoTo } from '../utils/discordLogin'
import { afterLoyalty } from '../utils/price'
import CatalogPicture, { pictureUrl } from '../components/CatalogPicture'
import Choice, { FACTIONS, regionOptions, StillToChoose, type Faction } from '../components/Choice'
import DiscountPill from '../components/DiscountPill'
import InfinityLoader from '../components/InfinityLoader'
import { AskInDiscord, DiscordIcon } from '../components/JoinDiscord'
import RegionSelector from '../components/RegionSelector'
import TeamNotice from '../components/TeamNotice'
import { CalendarDays, Check, Clock } from 'lucide-react'
import { SEO } from '../components/SEO'
import BackLink from '../components/ui/BackLink'
import Field from '../components/ui/Field'
import { FailedQuery } from '../components/ui/QueryError'
import NotFound from './NotFound'
import type { Region } from '../types/region'

function BundleDetail() {
  const { id } = useParams<{ id: string }>()
  const [searchParams, setSearchParams] = useSearchParams()
  const { isAuthenticated, isUnread } = useAuth()
  const [region, setRegion, saidRegion] = useRegion()
  const [characterName, setCharacterName] = useState('')
  const [characterRealm, setCharacterRealm] = useState('')
  const [faction, setFaction] = useState<Faction | ''>('')
  const [notes, setNotes] = useState('')
  const [showOrderForm, setShowOrderForm] = useState(false)

  // Who signed in to order it goes on where they were, once: not again when the page is loaded again, or back from the order
  useEffect(() => {
    if (searchParams.get('order') !== 'true' || !isAuthenticated) return
    setShowOrderForm(true)
    const next = new URLSearchParams(searchParams)
    next.delete('order')
    setSearchParams(next, { replace: true })
  }, [searchParams, setSearchParams, isAuthenticated])

  const query = useQuery({
    queryKey: ['bundle', id, region],
    queryFn: () => marketingApi.getBundle(id!, region),
    enabled: !!id,
    // While the price of another region comes, the page and what they wrote stay where they are
    placeholderData: (before) => (before?.data.id === id ? before : undefined),
  })
  const { refetch, isPlaceholderData: isCheckingPrice } = query

  const bundle = query.data?.data

  const { data: discountPreviewData } = useQuery({
    queryKey: ['customer-discount-preview'],
    queryFn: () => customerApi.getDiscountPreview(),
    staleTime: 5 * 60 * 1000,
    enabled: isAuthenticated,
  })
  const loyaltyDiscount = discountPreviewData?.data?.discount_percentage || 0
  const loyaltyTierDisplay = discountPreviewData?.data?.tier_display || ''
  const loyaltyTierColor = discountPreviewData?.data?.color || ''

  const askFor = useOrderId(`bundle/${id}`)
  const goToOrder = useGoToOrder()
  const createOrderMutation = useMutation({
    mutationFn: (orderData: {
      bundle_id: string
      character_name: string
      character_realm: string
      region: Region
      faction: Faction
      notes?: string
      expected_price: number
    }) => askFor(orderData, (order_id) => ordersApi.create({ ...orderData, order_id })),
    onSuccess: (response) => goToOrder(response.data.order_number),
    onError: (error: any) => {
      toast.error(`Failed to create order: ${apiReason(error, error.message || 'Unknown error')}`)
      // It may have ended, been sold out or changed its price since the page was opened.
      if ([400, 409].includes(error.response?.status)) refetch()
    },
  })

  // Also until the page of the order is there: they do not order twice
  const isOrdering = createOrderMutation.isPending || createOrderMutation.isSuccess

  const openOrderForm = () => {
    if (isAuthenticated) return setShowOrderForm(true)
    const here = new URLSearchParams(searchParams)
    here.set('order', 'true')
    loginAndGoTo(`/bundle/${id}?${here}`)
  }

  const handleOrder = () => {
    if (!bundle || !characterName || !characterRealm || !saidRegion || !faction) return

    // Create bundle order - backend handles pricing and notes
    createOrderMutation.mutate({
      bundle_id: bundle.id,
      character_name: characterName,
      character_realm: characterRealm,
      region: saidRegion,
      faction,
      notes: notes || undefined,
      expected_price: bundle.price,
    })
  }

  if (query.isLoading) {
    return (
      <div className="py-12">
        <div className="container mx-auto px-4">
          <div className="text-center flex flex-col items-center gap-4">
            <InfinityLoader size="lg" color="gold" />
            <p className="text-gray-400">Loading bundle...</p>
          </div>
        </div>
      </div>
    )
  }

  if (!bundle) {
    if (!isNotThere(query.error)) return <div className="container mx-auto max-w-xl px-4 py-12"><FailedQuery query={query} what="this bundle" /></div>
    return <NotFound what="Bundle" others={{ to: ROUTES.bundles(), label: 'Browse Bundles' }}>It may have ended.</NotFound>
  }

  const saving = bundleSaving(bundle)
  const isSoldHere = bundle.price > 0
  // What they pay. The API takes the discount of their tier off by itself
  const toPay = afterLoyalty(bundle.price, loyaltyDiscount)
  const isFormOpen = isSoldHere && showOrderForm && isAuthenticated && bundle.is_available

  const bundleJsonLd: Record<string, unknown> = {
    "@context": "https://schema.org",
    "@type": "Product",
    "name": bundle.name,
    "description": bundle.description || `${bundle.name}: several WoW boosting services together, paid with in-game gold.`,
    "brand": { "@type": "Organization", "name": "Infinity Boost" },
    ...(isSoldHere ? {
      "offers": {
        "@type": "Offer",
        "price": String(bundle.price),
        "priceCurrency": "XAU",
        "availability": bundle.is_available ? "https://schema.org/InStock" : "https://schema.org/OutOfStock",
      },
    } : {}),
    ...(bundle.items.length > 0 ? {
      "isRelatedTo": bundle.items.map((item) => ({
        "@type": "Product",
        "name": item.service_name,
      })),
    } : {}),
    ...(bundle.image_url ? { "image": pictureUrl(bundle.image_url) } : {}),
  }

  return (
    <div className="py-8 sm:py-12">
      <SEO
        title={`${bundle.name} | Bundle Deal`}
        description={bundle.description || `${bundle.name}: several WoW boosting services together, paid with in-game gold.`}
        keywords="WoW bundle, WoW boost deal, discount boost, World of Warcraft"
        canonical={`https://infinityboost.me/bundle/${bundle.id}`}
        ogImage={bundle.image_url ? pictureUrl(bundle.image_url) : undefined}
        jsonLd={bundleJsonLd}
      />
      <div className="container mx-auto px-4">
        {/* Breadcrumb */}
        <div className="mb-6">
          <BackLink to={ROUTES.bundles(bundle.game_id)}>Bundles</BackLink>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-8">
          {/* Bundle Image & Info */}
          <div>
            <CatalogPicture src={bundle.image_url} alt={bundle.name} category="bundles" className="h-64 sm:h-80 mb-6 rounded-xl">
              <div className="absolute top-4 left-4 bg-wow-gold text-black text-sm font-bold px-3 py-1 rounded-full">Bundle Deal</div>
            </CatalogPicture>

            {/* Description */}
            <div className="card p-6">
              <h1 className="text-2xl sm:text-3xl font-bold mb-4">{bundle.name}</h1>
              <p className="text-gray-400 mb-6">{bundle.description}</p>

              {/* Limited availability */}
              {bundle.max_purchases && (
                <div className="bg-orange-500/10 border border-orange-500/30 rounded-lg p-3 mb-4">
                  <div className="flex items-center gap-2 text-orange-400">
                    <Clock size={16} aria-hidden="true" />
                    <span className="font-semibold">Limited Availability</span>
                  </div>
                  <p className="text-sm text-gray-400 mt-1">
                    Only {Math.max(0, bundle.max_purchases - bundle.times_purchased)} of {counted(bundle.max_purchases, 'bundle')} left.
                  </p>
                </div>
              )}

              {/* Time-limited */}
              {bundle.ends_at && (
                <div className="bg-blue-500/10 border border-blue-500/30 rounded-lg p-3">
                  <div className="flex items-center gap-2 text-blue-400">
                    <CalendarDays size={16} aria-hidden="true" />
                    <span className="font-semibold">Limited Time Offer</span>
                  </div>
                  <p className="text-sm text-gray-400 mt-1">
                    Available until {formatDate(bundle.ends_at)}
                  </p>
                </div>
              )}
            </div>
          </div>

          {/* Order Section */}
          <div>
            {/* Included Services */}
            <div className="card p-6 mb-6">
              <h2 className="font-bold text-lg mb-4">What's Included</h2>
              <ul className="space-y-3">
                {bundle.items.map((item) => (
                  <li key={item.id} className="flex items-start gap-3 p-3 bg-gray-800/50 rounded-lg">
                    <Check size={16} className="shrink-0 text-green-400 mt-1" aria-hidden="true" />
                    <div>
                      <div className="font-semibold">
                        {item.quantity > 1 && <span className="text-wow-gold">{item.quantity}x </span>}
                        {item.service_name}
                      </div>
                      {item.service_description && (
                        <p className="text-sm text-gray-400 mt-1">{item.service_description}</p>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
              {isSoldHere && (
                <TeamNotice boosters={bundle.required_boosters} roles={bundle.role_template} className="text-sm mt-4" />
              )}
            </div>

            {/* Pricing */}
            {isSoldHere && (
              <div className="card p-6 mb-6">
                {/* Each name on the line of the other one, and each price too */}
                <div className={`grid grid-flow-col grid-rows-[auto_auto] items-baseline gap-x-4 ${saving ? 'justify-between' : 'justify-center text-center'}`}>
                  {saving && <>
                    <div className="text-gray-400 text-sm">Regular Price</div>
                    <div className="text-gray-400 line-through text-xl">{formatGold(saving.regular)}</div>
                  </>}
                  <div className={`text-gray-400 text-sm ${saving ? 'text-right' : ''}`}>Bundle Price</div>
                  <div className={`flex flex-wrap items-baseline gap-x-3 ${saving ? 'justify-end' : 'justify-center'}`}>
                    {toPay !== bundle.price && <span className="text-gray-400 line-through">{formatGold(bundle.price)}</span>}
                    <span className="text-wow-gold font-bold text-2xl sm:text-3xl">{formatGold(toPay)}</span>
                  </div>
                </div>
                <div className="mt-3 flex flex-col items-center gap-2 text-center text-sm empty:hidden">
                  {saving && <DiscountPill isBig>{savingText(saving)}</DiscountPill>}
                  {loyaltyDiscount > 0 && (
                    <div className="font-semibold" style={{ color: loyaltyTierColor || '#4ade80' }}>
                      Your {loyaltyTierDisplay} tier saves you {formatGold(bundle.price - toPay)} on this bundle
                    </div>
                  )}
                  {bundle.times_purchased > 1 && <p className="text-gray-400">Bought {bundle.times_purchased} times</p>}
                </div>
              </div>
            )}

            {/* Region Selector. The form asks for it too, and it is asked once */}
            {!isFormOpen && <div className="card p-6 mb-6">
              <h2 className="font-bold text-lg mb-4">Region</h2>
              <RegionSelector value={region} onChange={setRegion} />
            </div>}

            {/* Order Form or Button */}
            {!isSoldHere ? (
              <div className="w-full text-center py-4 bg-gray-800 rounded-lg text-gray-400">
                This bundle is not available in the {region.toUpperCase()} region
              </div>
            ) : !isFormOpen ? (
              <button
                onClick={openOrderForm}
                disabled={!bundle.is_available || isUnread}
                className="w-full btn-primary py-4 text-lg inline-flex items-center justify-center gap-2"
              >
                {!bundle.is_available ? 'Currently Unavailable' : isAuthenticated || isUnread ? 'Order This Bundle' : <><DiscordIcon /> Sign In to Order</>}
              </button>
            ) : (
              <div className="card p-6">
                <h2 className="font-bold text-lg mb-4">Complete Your Order</h2>

                <div className="space-y-4">
                  <Field label="Character Name" required>
                    {(control) => (
                      <input {...control} type="text" value={characterName} onChange={(e) => setCharacterName(e.target.value)} placeholder="Your character name" className="input" />
                    )}
                  </Field>
                  <Field label="Realm" required>
                    {(control) => (
                      <input {...control} type="text" value={characterRealm} onChange={(e) => setCharacterRealm(e.target.value)} placeholder="e.g., Illidan, Ragnaros" className="input" />
                    )}
                  </Field>

                  <Choice id="bundle-region" name="Region" options={regionOptions()} value={saidRegion ?? ''} onChange={setRegion} />
                  <Choice id="bundle-faction" name="Faction" options={FACTIONS} value={faction} onChange={setFaction} />

                  <Field label="Notes" optional>
                    {(control) => (
                      <textarea {...control} value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Any special requests or information..." rows={3} className="input" />
                    )}
                  </Field>

                  <StillToChoose names={[!characterName && 'Character Name', !characterRealm && 'Realm', !saidRegion && 'Region', !faction && 'Faction']} />
                  <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-3">
                    <button type="button" onClick={() => setShowOrderForm(false)} className="btn-secondary">Cancel</button>
                    <button
                      type="button"
                      onClick={handleOrder}
                      disabled={isOrdering || isCheckingPrice || !characterName || !characterRealm || !saidRegion || !faction}
                      className="btn-primary"
                    >
                      {isOrdering ? 'Creating Order...' : isCheckingPrice ? 'Checking price...' : `Order for ${formatGold(toPay)}`}
                    </button>
                  </div>
                </div>
              </div>
            )}
            <AskInDiscord />
          </div>
        </div>
      </div>
    </div>
  )
}

export default BundleDetail
