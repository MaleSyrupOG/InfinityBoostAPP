import { formatGold } from '../utils/format'
import { BALANCE_KEYS } from '../utils/balance'
import { afterLoyalty, discountName } from '../utils/price'
import { goToFirstWrong, nameProblem } from '../utils/fields'
import { apiReason } from '../utils/apiError'
import { useState, useEffect, useRef } from 'react'
import { flushSync } from 'react-dom'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Service, ordersApi, servicesApi, marketingApi, customerApi, CreateOrderData, SavedCharacter, UpdateCharacterData } from '../services/api'
import { clearStoredReferralCode, getStoredReferralCode } from '../hooks/useReferral'
import { useGoToOrder } from '../hooks/useGoToOrder'
import { useOrderId } from '../hooks/useOrderId'
import { useAuth } from '../context/AuthContext'
import { getRegionPrice, REGIONS, type Region } from '../types/region'
import { AxiosError } from 'axios'
import type { Faction } from './Choice'
import PriceSum, { UseBalance } from './PriceSum'
import TeamNotice from './TeamNotice'
import Modal from './ui/Modal'
import OrderFormFields, { getSelectChoices } from './OrderFormFields'
import type { FormData, FormErrors } from './OrderFormFields'

/** What fills in the window: an order of before, or a favorite. */
export interface ReorderData {
  character_name: string
  character_realm: string
  character_class: string | null
  faction: 'alliance' | 'horde'
  region: 'eu' | 'us' | 'kr' | 'tw'
  selected_options: Record<string, unknown> | null
  notes: string | null
  reorder_from_id?: string
  favorite_id?: string
  /** As its banner calls it. */
  from: string
}

/** What was written over the saved character that was chosen. */
function changesOf(saved: SavedCharacter, form: FormData): UpdateCharacterData {
  const [name, realm] = [form.character_name.trim(), form.character_realm.trim()]
  return {
    ...(name !== saved.name && { name }),
    ...(realm !== saved.realm && { realm }),
    ...(form.faction && form.faction !== saved.faction && { faction: form.faction }),
    ...(form.region && form.region !== saved.region && { region: form.region }),
    ...((form.character_class || '') !== (saved.character_class || '') && { character_class: form.character_class || null }),
  }
}

interface OrderModalProps {
  service: Service
  /** The one whose prices the page shows, and the one that they said, if they have. */
  region: Region
  saidRegion: Region | null
  isOpen: boolean
  onClose: () => void
  reorderData?: ReorderData
}

function OrderModal({ service, region: shownRegion, saidRegion, isOpen, onClose, reorderData }: OrderModalProps) {
  const { isAuthenticated } = useAuth()
  const queryClient = useQueryClient()

  // What they wrote stays while the window is closed: the page of the order that they make takes this one away
  const [formData, setFormData] = useState<FormData>({
    character_name: '',
    character_realm: '',
    character_class: '',
    region: '',
    faction: '',
    notes: '',
    referral_code: '',
    selected_options: {},
  })
  const region = formData.region || shownRegion
  const regions = REGIONS.filter((one) => getRegionPrice(service, one) > 0)
  /** A region that comes from outside of the form. Where the service is not sold there is no choice to show it, so the form asks for one. */
  const soldIn = (wanted: string | null) => regions.find((one) => one === wanted) ?? ''
  const [errors, setErrors] = useState<FormErrors>({})
  const [useAffiliateBalance, setUseAffiliateBalance] = useState(false)
  const [useLoyaltyBalance, setUseLoyaltyBalance] = useState(false)
  const [apiError, setApiError] = useState<string | null>(null)
  const [selectedCharacterId, setSelectedCharacterId] = useState<string | null>(null)
  const [selectedCharacterSnapshot, setSelectedCharacterSnapshot] = useState<SavedCharacter | null>(null)
  const [updatesCharacter, setUpdatesCharacter] = useState(false)

  const { data: savedCharactersData } = useQuery({
    queryKey: ['saved-characters'],
    queryFn: () => customerApi.getCharacters(),
    enabled: isAuthenticated && isOpen,
  })

  const savedCharacters: SavedCharacter[] = savedCharactersData?.data || []

  const { data: affiliateBalanceData } = useQuery({
    queryKey: ['affiliate-balance'],
    queryFn: () => marketingApi.getAffiliateBalance(),
    enabled: isAuthenticated && isOpen,
  })

  const affiliateBalance = affiliateBalanceData?.data?.balance || 0
  const hasAffiliateBalance = affiliateBalanceData?.data?.has_balance || false

  const { data: loyaltyBalanceData } = useQuery({
    queryKey: ['loyalty-balance'],
    queryFn: () => customerApi.getLoyaltyBalance(),
    enabled: isAuthenticated && isOpen,
  })

  const loyaltyBalance = loyaltyBalanceData?.data?.balance || 0
  const hasLoyaltyBalance = loyaltyBalanceData?.data?.has_balance || false

  const { data: discountPreviewData } = useQuery({
    queryKey: ['customer-discount-preview'],
    queryFn: () => customerApi.getDiscountPreview(),
    staleTime: 5 * 60 * 1000,
    enabled: isAuthenticated && isOpen,
  })
  const loyaltyDiscount = discountPreviewData?.data?.discount_percentage || 0
  const loyaltyTierDisplay = discountPreviewData?.data?.tier_display || ''

  // A number is priced once it is typed: the "1" of "12" may be below the minimum.
  const [pricedOptions, setPricedOptions] = useState(formData.selected_options)
  useEffect(() => {
    const timer = setTimeout(() => setPricedOptions(formData.selected_options), 300)
    return () => clearTimeout(timer)
  }, [formData.selected_options])

  // The API works out the price with the sale and the options, so what is shown here is what is charged.
  const { data: priceData, error: priceError, isFetching, refetch: refetchPrice } = useQuery({
    queryKey: ['service-price', service.id, region, pricedOptions],
    queryFn: () => servicesApi.getPrice(service.id, region, pricedOptions),
    enabled: isOpen,
    placeholderData: keepPreviousData,
    gcTime: 0,
  })
  const isCheckingPrice = isFetching || pricedOptions !== formData.selected_options
  const price = priceError ? undefined : priceData?.data

  // The API says what a code gives, or why it is not valid, once it is typed.
  const code = formData.referral_code.trim()
  const [checkedCode, setCheckedCode] = useState('')
  useEffect(() => {
    const timer = setTimeout(() => setCheckedCode(code), 400)
    return () => clearTimeout(timer)
  }, [code])
  const { data: codeData, error: codeError } = useQuery({
    queryKey: ['order-code', checkedCode],
    queryFn: () => customerApi.checkOrderCode(checkedCode),
    enabled: isAuthenticated && isOpen && checkedCode !== '',
    retry: false,
    gcTime: 0,
    // Asked once: if the answer to an order is lost, that order has used up the code, and it has to be sent again as it was.
    staleTime: Infinity,
  })
  const codeRefused = (codeError as AxiosError | null)?.response?.status === 400 && checkedCode === code
  const codeProblem = codeRefused ? apiReason(codeError, 'This code is not valid.') : null
  // The one of a link is still sent, for whoever came with it. One that they wrote before the API said it stays where they can take it out
  const asksForCode = discountPreviewData?.data?.takes_code !== false || (code !== '' && code !== getStoredReferralCode())

  // The one of a link was not written by them, so it does not stop their order: whoever has ordered before cannot use it.
  useEffect(() => {
    if (!codeRefused || code !== getStoredReferralCode()) return
    clearStoredReferralCode()
    setFormData(prev => ({ ...prev, referral_code: '' }))
  }, [codeRefused, code])

  // What came from outside of the form the last time. The same again does not go over what they wrote since
  const lastSaid = useRef<Region | null>(null), lastCode = useRef<string | null>(null)
  useEffect(() => {
    if (!isOpen) {
      setErrors({})
      setApiError(null)
      return
    }
    const storedCode = getStoredReferralCode(), isNewRegion = saidRegion !== lastSaid.current, isNewCode = storedCode !== lastCode.current
    lastSaid.current = saidRegion
    lastCode.current = storedCode
    setFormData(prev => ({ ...prev, ...(isNewRegion && { region: soldIn(saidRegion) }), ...(isNewCode && storedCode && { referral_code: storedCode }) }))
  }, [isOpen]) // eslint-disable-line react-hooks/exhaustive-deps

  // Filled in once with an order of before, or a favorite. It is still that one when the window is opened again
  const [filledFrom, setFilledFrom] = useState<ReorderData>()
  useEffect(() => {
    if (!isOpen || !reorderData || reorderData === filledFrom) return
    setFilledFrom(reorderData)
    setSelectedCharacterId(null)
    setSelectedCharacterSnapshot(null)
    setUpdatesCharacter(false)
    // The API refuses an option or a choice the service no longer has, and the form does not show them:
    // there is no field to take the option out, and the list looks as if nothing were chosen.
    const isOffered = ([name, value]: [string, unknown]) => {
      const option = service.options.find((option) => option.name === name)
      if (option?.option_type !== 'select') return !!option
      return getSelectChoices(option.choices).some((choice) => String(choice.value) === String(value))
    }
    setFormData({
      character_name: reorderData.character_name,
      character_realm: reorderData.character_realm,
      character_class: reorderData.character_class || '',
      region: soldIn(reorderData.region),
      faction: reorderData.faction,
      notes: reorderData.notes || '',
      referral_code: getStoredReferralCode() || '',
      selected_options: Object.fromEntries(Object.entries(reorderData.selected_options || {}).filter(isOffered)),
    })
    // Not on the service: a catalogue refresh would write over what the customer is typing.
  }, [isOpen, reorderData]) // eslint-disable-line react-hooks/exhaustive-deps

  const askFor = useOrderId(service.id)
  const goToOrder = useGoToOrder()
  const createOrder = useMutation({
    mutationFn: ({ order }: { order: CreateOrderData; saved: { id: string; changes: UpdateCharacterData } | null }) =>
      askFor(order, (order_id) => ordersApi.create({ ...order, order_id })),
    // With what was sent: the form can have something else by now.
    onSuccess: (response, { order: sent, saved }) => {
      if (sent.referral_code === getStoredReferralCode()) clearStoredReferralCode() // the one of a link waits if they used another
      queryClient.invalidateQueries({ queryKey: ['orders'] })
      queryClient.invalidateQueries({ queryKey: ['my-orders'] })
      if (sent.favorite_id) queryClient.invalidateQueries({ queryKey: ['favorites'] })
      for (const queryKey of [...BALANCE_KEYS, ['customer-discount-preview']]) queryClient.invalidateQueries({ queryKey })
      keepCharacter(sent, saved)
      goToOrder(response.data.order_number)
    },
    onError: (error: AxiosError) => {
      setApiError(apiReason(error, 'Failed to create order. Please try again.'))
      if (error.response?.status !== 409) return
      // Something that they saw is not true any more: the price, their balance or their discount
      refetchPrice()
      for (const queryKey of [...BALANCE_KEYS, ['customer-discount-preview']]) queryClient.invalidateQueries({ queryKey })
    },
  })

  /** Of a saved character, the changes that they asked to save too. A new one is saved for the next order. */
  const keepCharacter = (sent: CreateOrderData, saved: { id: string; changes: UpdateCharacterData } | null) => {
    const refresh = () => queryClient.invalidateQueries({ queryKey: ['saved-characters'] })
    if (saved) {
      if (Object.keys(saved.changes).length === 0) return
      customerApi.updateCharacter(saved.id, saved.changes).then(refresh)
        .catch((err) => console.error('Failed to update saved character:', err))
      return
    }
    const isSaved = savedCharacters.some((one) => (
      one.name.toLowerCase() === sent.character_name.toLowerCase() && one.realm.toLowerCase() === sent.character_realm.toLowerCase()
        && one.region.toLowerCase() === sent.region.toLowerCase()
    ))
    if (!isAuthenticated || isSaved || savedCharacters.length >= 10) return
    customerApi.createCharacter({
      name: sent.character_name, realm: sent.character_realm, region: sent.region, faction: sent.faction, character_class: sent.character_class,
    }).then(refresh).catch((err) => console.error('Failed to auto-save character:', err))
  }

  // Back from the page of the order, the window is for another one
  useEffect(() => {
    if (createOrder.isSuccess) createOrder.reset()
  }, [isOpen]) // eslint-disable-line react-hooks/exhaustive-deps

  // As the API asks for them: a choice, at least one unit or a ticked box.
  const missingOptions = service.options.filter(
    (option) => option.is_required && !formData.selected_options[option.name],
  )

  // In the order of the form
  const missing = [
    !formData.character_name.trim() && 'Character Name', !formData.character_realm.trim() && 'Realm', !formData.region && 'Region', !formData.faction && 'Faction',
    ...missingOptions.map(({ name }) => name),
  ].filter((name) => name !== false)

  const whatIsWrong = (): FormErrors => {
    const problems: FormErrors = {
      character_name: nameProblem('Character name', formData.character_name),
      character_realm: nameProblem('Realm', formData.character_realm),
      region: formData.region ? undefined : 'Region is required',
      faction: formData.faction ? undefined : 'Faction is required',
      ...Object.fromEntries(missingOptions.map(({ name }) => [`option_${name}`, `${name} is required`])),
    }
    return Object.fromEntries(Object.entries(problems).filter(([, problem]) => problem))
  }

  const handleSubmit = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    setApiError(null)

    const problems = whatIsWrong()
    flushSync(() => setErrors(problems))
    // The code too: what is wrong with it is said as soon as it is written
    if (Object.keys(problems).length > 0 || codeProblem) return goToFirstWrong(e.currentTarget)
    if (!formData.region || !formData.faction || !price || isCheckingPrice) return

    const selectedOpts = Object.keys(formData.selected_options).length > 0
      ? formData.selected_options
      : undefined

    const order: CreateOrderData = {
      service_id: service.id,
      character_name: formData.character_name.trim(),
      character_realm: formData.character_realm.trim(),
      character_class: formData.character_class || undefined,
      faction: formData.faction,
      region: formData.region,
      selected_options: selectedOpts,
      notes: formData.notes || undefined,
      referral_code: code || undefined,
      use_affiliate_balance: discountAmount > 0,
      affiliate_balance_amount: discountAmount,
      use_loyalty_balance: loyaltyBalanceDiscount > 0,
      loyalty_balance_amount: loyaltyBalanceDiscount,
      reorder_from_id: filledFrom?.reorder_from_id,
      favorite_id: filledFrom?.favorite_id,
      expected_price: price.total_gold,
      expected_to_pay: finalPrice,
    }
    createOrder.mutate({ order, saved: selectedCharacterSnapshot && { id: selectedCharacterSnapshot.id, changes: updatesCharacter ? characterChanges : {} } })
  }

  const handleOptionChange = (optionName: string, value: unknown) => {
    setFormData(prev => ({
      ...prev,
      selected_options: { ...prev.selected_options, [optionName]: value },
    }))
    if (errors[`option_${optionName}`]) {
      setErrors(prev => {
        const next = { ...prev }
        delete next[`option_${optionName}`]
        return next
      })
    }
  }

  const clearCharacterErrors = () => {
    setErrors(prev => {
      const next = { ...prev }
      delete next.character_name
      delete next.character_realm
      delete next.region
      delete next.faction
      return next
    })
  }

  const handleCharacterSelect = (characterId: string) => {
    setUpdatesCharacter(false)
    if (characterId === '') {
      setSelectedCharacterId(null)
      setSelectedCharacterSnapshot(null)
      setFormData(prev => ({
        ...prev,
        character_name: '',
        character_realm: '',
        character_class: '',
        region: soldIn(saidRegion),
        faction: '',
      }))
      clearCharacterErrors()
      return
    }

    const character = savedCharacters.find(c => c.id === characterId)
    if (!character) return

    setSelectedCharacterId(characterId)
    setSelectedCharacterSnapshot({ ...character })
    setFormData(prev => ({
      ...prev,
      character_name: character.name,
      character_realm: character.realm,
      character_class: character.character_class || '',
      region: soldIn(character.region),
      faction: character.faction as Faction,
    }))
    clearCharacterErrors()
  }

  const handleFieldChange = (field: string, value: string) => {
    setFormData(prev => ({ ...prev, [field]: value }))
    if (errors[field]) {
      setErrors(prev => {
        const next = { ...prev }
        delete next[field]
        return next
      })
    }
  }

  const characterChanges = selectedCharacterSnapshot ? changesOf(selectedCharacterSnapshot, formData) : {}

  const basePrice = price?.total_gold ?? 0
  // As the API: the loyalty discount comes off the whole price, and the balances pay what is left.
  const discountedPrice = afterLoyalty(basePrice, loyaltyDiscount)
  const loyaltyDiscountGold = basePrice - discountedPrice
  // The tick goes away when Discord spends all of it, and the rest of the sum has to stay
  const usesAffiliateBalance = useAffiliateBalance && hasAffiliateBalance
  const discountAmount = usesAffiliateBalance ? Math.min(affiliateBalance, discountedPrice) : 0
  const afterAffiliatePrice = discountedPrice - discountAmount
  const loyaltyBalanceDiscount = useLoyaltyBalance ? Math.min(loyaltyBalance, afterAffiliatePrice) : 0
  const finalPrice = afterAffiliatePrice - loyaltyBalanceDiscount

  return (
    <Modal isOpen={isOpen} onClose={onClose} title="Place Order">
      <div className="bg-wow-accent rounded-lg p-3 sm:p-4 mb-4">
        <h3 className="font-bold break-words">{service.name}</h3>
        <p className="text-sm text-gray-400 break-words">{service.description}</p>
        <TeamNotice boosters={service.default_boosters_required} className="text-sm mt-2" />
        {/* As its card in the shop has it. What a balance pays is in the sum */}
        {price && (
          <p className="mt-2 flex flex-wrap items-baseline gap-x-2">
            {discountedPrice < price.full_price && <span className="text-gray-400 line-through text-sm">{formatGold(price.full_price)}</span>}
            <span className="text-wow-gold text-lg font-bold">{formatGold(discountedPrice)} ({region.toUpperCase()})</span>
          </p>
        )}
      </div>
      <OrderFormFields
        service={service}
        region={region}
        regions={regions}
        formData={formData}
        errors={errors}
        onFieldChange={handleFieldChange}
        onOptionChange={handleOptionChange}
        onCharacterSelect={handleCharacterSelect}
        selectedCharacterId={selectedCharacterId}
        selectedCharacterSnapshot={selectedCharacterSnapshot}
        savedCharacters={savedCharacters}
        isAuthenticated={isAuthenticated}
        submitLabel={isCheckingPrice ? 'Checking price...' : price ? `Order for ${formatGold(finalPrice)}` : 'Price unavailable'}
        canSubmit={!!price && !isCheckingPrice}
        missing={missing}
        asksForCode={asksForCode}
        codeProblem={codeProblem}
        codeGives={checkedCode === code ? codeData?.data.message ?? null : null}
        apiError={apiError}
        onSubmit={handleSubmit}
        onClose={onClose}
        isSubmitting={createOrder.isPending || createOrder.isSuccess} // until the page of the order is there: they do not order twice
        reorderData={filledFrom ?? null}
        characterUpdate={selectedCharacterSnapshot && Object.keys(characterChanges).length > 0
          ? { name: selectedCharacterSnapshot.name, isWanted: updatesCharacter, onChange: setUpdatesCharacter } : null}
        balances={isAuthenticated && (
          <div className="empty:hidden">
            <UseBalance name="affiliate" has={hasAffiliateBalance ? affiliateBalance : 0} isUsed={usesAffiliateBalance} onChange={setUseAffiliateBalance} />
            <UseBalance name="milestone" has={hasLoyaltyBalance ? loyaltyBalance : 0} isUsed={useLoyaltyBalance} onChange={setUseLoyaltyBalance} />
          </div>
        )}
        sum={priceError ? (
          <p className="text-red-400 text-sm" role="alert">
            {apiReason(priceError, 'The price could not be loaded.')}{' '}
            <button type="button" onClick={() => refetchPrice()} className="underline min-h-[44px]">Try again</button>
          </p>
        ) : price && (
          <PriceSum
            isBusy={isCheckingPrice} toPay={finalPrice}
            lines={[
              ['Service', price.full_price], [price.sale_name ?? 'Sale', basePrice - price.full_price], [discountName(loyaltyTierDisplay, loyaltyDiscount), -loyaltyDiscountGold],
              ['Affiliate balance', -discountAmount], ['Milestone balance', -loyaltyBalanceDiscount],
            ]}
          />
        )}
      />
    </Modal>
  )
}

export default OrderModal
