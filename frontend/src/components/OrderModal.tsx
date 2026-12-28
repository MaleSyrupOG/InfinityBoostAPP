import { formatGold } from '../utils/format'
import { BALANCE_KEYS } from '../utils/balance'
import { afterLoyalty } from '../utils/price'
import { apiReason } from '../utils/apiError'
import { useState, useEffect } from 'react'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Service, ordersApi, servicesApi, marketingApi, customerApi, CreateOrderData, SavedCharacter, UpdateCharacterData } from '../services/api'
import { clearStoredReferralCode, getStoredReferralCode } from '../hooks/useReferral'
import { useOrderId } from '../hooks/useOrderId'
import { useAuth } from '../context/AuthContext'
import type { Region } from '../types/region'
import { AxiosError } from 'axios'
import { lockScroll, unlockScroll } from './admin/shared/scrollLock'
import OrderConfirmation from './OrderConfirmation'
import type { OrderDetails } from './OrderConfirmation'
import OrderPricingSection from './OrderPricingSection'
import OrderFormFields, { getSelectChoices } from './OrderFormFields'
import type { FormData, FormErrors } from './OrderFormFields'

interface ReorderData {
  character_name: string
  character_realm: string
  character_class: string | null
  faction: 'alliance' | 'horde'
  region: 'eu' | 'us' | 'kr' | 'tw'
  selected_options: Record<string, unknown> | null
  notes: string | null
  reorder_from_id: string
  order_number: string
}

interface OrderModalProps {
  service: Service
  region: Region
  isOpen: boolean
  onClose: () => void
  reorderData?: ReorderData
}

function OrderModal({ service, region, isOpen, onClose, reorderData }: OrderModalProps) {
  const { isAuthenticated } = useAuth()
  const queryClient = useQueryClient()

  const [formData, setFormData] = useState<FormData>({
    character_name: '',
    character_realm: '',
    character_class: '',
    faction: 'alliance',
    notes: '',
    referral_code: '',
    selected_options: {},
  })
  const [errors, setErrors] = useState<FormErrors>({})
  const [orderNumber, setOrderNumber] = useState<string | null>(null)
  const [verificationCode, setVerificationCode] = useState<string | null>(null)
  const [codeCopied, setCodeCopied] = useState(false)
  const [orderDetails, setOrderDetails] = useState<OrderDetails | null>(null)
  const [useAffiliateBalance, setUseAffiliateBalance] = useState(false)
  const [useLoyaltyBalance, setUseLoyaltyBalance] = useState(false)
  const [apiError, setApiError] = useState<string | null>(null)
  const [selectedCharacterId, setSelectedCharacterId] = useState<string | null>(null)
  const [selectedCharacterSnapshot, setSelectedCharacterSnapshot] = useState<SavedCharacter | null>(null)
  const [showUpdatePrompt, setShowUpdatePrompt] = useState(false)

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
    enabled: isOpen && !orderNumber,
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
    enabled: isAuthenticated && isOpen && !orderNumber && checkedCode !== '',
    retry: false,
    gcTime: 0,
    // Asked once: if the answer to an order is lost, that order has used up the code, and it has to be sent again as it was.
    staleTime: Infinity,
  })
  const codeRefused = (codeError as AxiosError | null)?.response?.status === 400 && checkedCode === code
  const codeProblem = codeRefused ? apiReason(codeError, 'This code is not valid.') : null

  // The one of a link was not written by them, so it does not stop their order: whoever has ordered before cannot use it.
  useEffect(() => {
    if (!codeRefused || code !== getStoredReferralCode()) return
    clearStoredReferralCode()
    setFormData(prev => ({ ...prev, referral_code: '' }))
  }, [codeRefused, code])

  useEffect(() => {
    if (!isOpen) {
      setOrderNumber(null)
      setVerificationCode(null)
      setCodeCopied(false)
      setOrderDetails(null)
      setFormData({
        character_name: '',
        character_realm: '',
        character_class: '',
        faction: 'alliance',
        notes: '',
        referral_code: '',
        selected_options: {},
      })
      setUseAffiliateBalance(false)
      setUseLoyaltyBalance(false)
      setErrors({})
      setApiError(null)
      setSelectedCharacterId(null)
      setSelectedCharacterSnapshot(null)
      setShowUpdatePrompt(false)
      return
    }
    const storedCode = getStoredReferralCode()
    if (storedCode) setFormData(prev => ({ ...prev, referral_code: storedCode }))
  }, [isOpen])

  // Pre-fill form from reorder data when modal opens
  useEffect(() => {
    if (!isOpen || !reorderData) return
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
      faction: reorderData.faction,
      notes: reorderData.notes || '',
      referral_code: getStoredReferralCode() || '',
      selected_options: Object.fromEntries(Object.entries(reorderData.selected_options || {}).filter(isOffered)),
    })
    // Not on the service: a catalogue refresh would write over what the customer is typing.
  }, [isOpen, reorderData]) // eslint-disable-line react-hooks/exhaustive-deps

  // Lock body scroll while modal is open
  useEffect(() => {
    if (!isOpen) return
    lockScroll()
    return () => unlockScroll()
  }, [isOpen])

  const { orderId, orderMade } = useOrderId(service.id)
  const createOrder = useMutation({
    mutationFn: (data: CreateOrderData) => ordersApi.create(data),
    // With what was sent: the window can be closed before the answer, and that empties the form.
    onSuccess: (response, sent) => {
      orderMade()
      if (sent.referral_code === getStoredReferralCode()) clearStoredReferralCode() // the one of a link waits if they used another
      setOrderNumber(response.data.order_number)
      setVerificationCode(response.data.verification_code)
      setOrderDetails({
        character_name: sent.character_name,
        character_realm: sent.character_realm,
        faction: sent.faction,
        total_gold: response.data.total_gold,
        needs_price: response.data.needs_price,
        paid_with_balance: response.data.paid_with_balance,
        affiliate_balance_used: response.data.affiliate_balance_used,
        loyalty_discount_display: response.data.loyalty_discount_display,
        payment_due_at: response.data.payment_due_at,
        pay_to: response.data.pay_to,
        required_boosters: response.data.required_boosters,
      })
      queryClient.invalidateQueries({ queryKey: ['customer-orders'] })
      queryClient.invalidateQueries({ queryKey: ['orders'] })
      queryClient.invalidateQueries({ queryKey: ['my-orders'] })
      for (const queryKey of BALANCE_KEYS) queryClient.invalidateQueries({ queryKey })

      // Check if saved character was modified (AC #4)
      if (selectedCharacterId && selectedCharacterSnapshot) {
        const hasChanges =
          formData.character_name.trim() !== selectedCharacterSnapshot.name ||
          formData.character_realm.trim() !== selectedCharacterSnapshot.realm ||
          formData.faction !== selectedCharacterSnapshot.faction ||
          (formData.character_class || '') !== (selectedCharacterSnapshot.character_class || '')
        if (hasChanges) {
          setShowUpdatePrompt(true)
          return
        }
      }

      // Auto-save character if new (AC #1)
      if (isAuthenticated && savedCharacters.length < 10 && !selectedCharacterId) {
        const submittedName = sent.character_name.toLowerCase()
        const submittedRealm = sent.character_realm.toLowerCase()
        const submittedRegion = sent.region.toLowerCase()
        const alreadyExists = savedCharacters.some(
          c => c.name.toLowerCase() === submittedName
            && c.realm.toLowerCase() === submittedRealm
            && c.region.toLowerCase() === submittedRegion
        )
        if (!alreadyExists) {
          customerApi.createCharacter({
            name: sent.character_name,
            realm: sent.character_realm,
            region: sent.region,
            faction: sent.faction,
            character_class: sent.character_class,
          }).then(() => {
            queryClient.invalidateQueries({ queryKey: ['saved-characters'] })
          }).catch((err) => {
            console.error('Failed to auto-save character:', err)
          })
        }
      }
    },
    onError: (error: AxiosError) => {
      setApiError(apiReason(error, 'Failed to create order. Please try again.'))
      if (error.response?.status !== 409) return
      // Something that they saw is not true any more: the price, their balance or their discount
      refetchPrice()
      for (const queryKey of [...BALANCE_KEYS, ['customer-discount-preview']]) queryClient.invalidateQueries({ queryKey })
    },
  })

  // As the API asks for them: a choice, at least one unit or a ticked box.
  const missingOptions = service.options.filter(
    (option) => option.is_required && !formData.selected_options[option.name],
  )

  const validateForm = (): boolean => {
    const newErrors: FormErrors = {}

    if (!formData.character_name.trim()) {
      newErrors.character_name = 'Character name is required'
    } else if (formData.character_name.trim().length < 2) {
      newErrors.character_name = 'Character name must be at least 2 characters'
    } else if (formData.character_name.trim().length > 50) {
      newErrors.character_name = 'Character name must be 50 characters or less'
    }

    if (!formData.character_realm.trim()) {
      newErrors.character_realm = 'Realm is required'
    } else if (formData.character_realm.trim().length < 2) {
      newErrors.character_realm = 'Realm must be at least 2 characters'
    } else if (formData.character_realm.trim().length > 50) {
      newErrors.character_realm = 'Realm must be 50 characters or less'
    }

    if (!formData.faction) {
      newErrors.faction = 'Faction is required'
    }

    for (const option of missingOptions) {
      newErrors[`option_${option.name}`] = `${option.name} is required`
    }

    setErrors(newErrors)

    if (Object.keys(newErrors).length > 0) {
      const errorToInputId: Record<string, string> = {
        character_name: 'order-character-name',
        character_realm: 'order-realm',
        faction: 'order-faction',
      }
      for (const option of service.options) {
        errorToInputId[`option_${option.name}`] = `order-option-${option.name}`
      }
      for (const key of Object.keys(newErrors)) {
        const inputId = errorToInputId[key]
        if (inputId) {
          const el = document.getElementById(inputId)
          if (el && 'focus' in el) {
            el.focus()
            break
          }
        }
      }
    }

    return Object.keys(newErrors).length === 0
  }

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    setApiError(null)

    if (!validateForm() || !price || isCheckingPrice) return
    if (codeProblem) {
      document.getElementById('order-referral')?.focus()
      return
    }

    const selectedOpts = Object.keys(formData.selected_options).length > 0
      ? formData.selected_options
      : undefined

    createOrder.mutate({
      service_id: service.id,
      character_name: formData.character_name.trim(),
      character_realm: formData.character_realm.trim(),
      character_class: formData.character_class || undefined,
      faction: formData.faction,
      region: region,
      selected_options: selectedOpts,
      notes: formData.notes || undefined,
      referral_code: code || undefined,
      use_affiliate_balance: discountAmount > 0,
      affiliate_balance_amount: discountAmount,
      use_loyalty_balance: loyaltyBalanceDiscount > 0,
      loyalty_balance_amount: loyaltyBalanceDiscount,
      reorder_from_id: reorderData?.reorder_from_id,
      expected_price: price.total_gold,
      expected_to_pay: finalPrice,
      order_id: orderId,
    })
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
      delete next.faction
      return next
    })
  }

  const handleCharacterSelect = (characterId: string) => {
    if (characterId === '') {
      setSelectedCharacterId(null)
      setSelectedCharacterSnapshot(null)
      setFormData(prev => ({
        ...prev,
        character_name: '',
        character_realm: '',
        character_class: '',
        faction: 'alliance',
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
      faction: character.faction as 'alliance' | 'horde',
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

  const handleUpdateCharacterYes = () => {
    if (!selectedCharacterId || !selectedCharacterSnapshot) return

    const changedFields: UpdateCharacterData = {}
    if (formData.character_name.trim() !== selectedCharacterSnapshot.name) {
      changedFields.name = formData.character_name.trim()
    }
    if (formData.character_realm.trim() !== selectedCharacterSnapshot.realm) {
      changedFields.realm = formData.character_realm.trim()
    }
    if (formData.faction !== selectedCharacterSnapshot.faction) {
      changedFields.faction = formData.faction
    }
    if ((formData.character_class || '') !== (selectedCharacterSnapshot.character_class || '')) {
      changedFields.character_class = formData.character_class || null
    }

    customerApi.updateCharacter(selectedCharacterId, changedFields)
      .then(() => {
        queryClient.invalidateQueries({ queryKey: ['saved-characters'] })
      })
      .catch((err) => {
        console.error('Failed to update saved character:', err)
      })

    setShowUpdatePrompt(false)
  }

  const handleUpdateCharacterNo = () => {
    setShowUpdatePrompt(false)
  }

  const basePrice = price?.total_gold ?? 0
  // As the API: the loyalty discount comes off the whole price, and the balances pay what is left.
  const discountedPrice = afterLoyalty(basePrice, loyaltyDiscount)
  const loyaltyDiscountGold = basePrice - discountedPrice
  // The switch goes away when Discord spends all of it, and the rest of the sum has to stay
  const usesAffiliateBalance = useAffiliateBalance && hasAffiliateBalance
  const discountAmount = usesAffiliateBalance ? Math.min(affiliateBalance, discountedPrice) : 0
  const afterAffiliatePrice = discountedPrice - discountAmount
  const loyaltyBalanceDiscount = useLoyaltyBalance ? Math.min(loyaltyBalance, afterAffiliatePrice) : 0
  const finalPrice = afterAffiliatePrice - loyaltyBalanceDiscount

  if (!isOpen) return null

  return (
    <div
      className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-3 sm:p-4 overflow-hidden"
      role="dialog"
      aria-modal="true"
      aria-labelledby="order-modal-title"
      data-lenis-prevent
    >
      <div className="bg-wow-card rounded-lg max-w-md w-full max-h-[90vh] overflow-y-auto overscroll-contain">
        <div className="p-4 sm:p-6">
          {orderNumber && orderDetails ? (
            <OrderConfirmation
              service={service}
              region={region}
              orderNumber={orderNumber}
              verificationCode={verificationCode}
              codeCopied={codeCopied}
              onCodeCopy={async () => {
                try {
                  await navigator.clipboard.writeText(verificationCode!)
                  setCodeCopied(true)
                  setTimeout(() => setCodeCopied(false), 2000)
                } catch {
                  // Clipboard API unavailable
                }
              }}
              orderDetails={orderDetails}
              discountAmount={orderDetails.affiliate_balance_used ?? 0}
              formatGold={formatGold}
              onClose={onClose}
              showUpdatePrompt={showUpdatePrompt}
              selectedCharacterId={selectedCharacterId}
              selectedCharacterSnapshot={selectedCharacterSnapshot}
              onUpdateCharacterYes={handleUpdateCharacterYes}
              onUpdateCharacterNo={handleUpdateCharacterNo}
            />
          ) : (
            <>
              <OrderPricingSection
                service={service}
                region={region}
                price={price}
                priceError={priceError ? apiReason(priceError, 'The price could not be loaded.') : null}
                onRetryPrice={() => refetchPrice()}
                finalPrice={finalPrice}
                formatGold={formatGold}
                hasAffiliateBalance={hasAffiliateBalance}
                isAuthenticated={isAuthenticated}
                affiliateBalance={affiliateBalance}
                useAffiliateBalance={usesAffiliateBalance}
                onToggleAffiliateBalance={() => setUseAffiliateBalance(!useAffiliateBalance)}
                discountAmount={discountAmount}
                hasLoyaltyBalance={hasLoyaltyBalance}
                loyaltyBalance={loyaltyBalance}
                useLoyaltyBalance={useLoyaltyBalance}
                onToggleLoyaltyBalance={() => setUseLoyaltyBalance(!useLoyaltyBalance)}
                loyaltyBalanceDiscount={loyaltyBalanceDiscount}
                loyaltyDiscount={loyaltyDiscount}
                loyaltyTierDisplay={loyaltyTierDisplay}
                loyaltyDiscountGold={loyaltyDiscountGold}
              />
              <OrderFormFields
                service={service}
                region={region}
                formData={formData}
                errors={errors}
                onFieldChange={handleFieldChange}
                onOptionChange={handleOptionChange}
                onCharacterSelect={handleCharacterSelect}
                selectedCharacterId={selectedCharacterId}
                selectedCharacterSnapshot={selectedCharacterSnapshot}
                savedCharacters={savedCharacters}
                isAuthenticated={isAuthenticated}
                formatGold={formatGold}
                submitLabel={isCheckingPrice ? 'Checking price...' : price ? `Order for ${formatGold(finalPrice)}` : 'Price unavailable'}
                canSubmit={!!price && !isCheckingPrice}
                missingOptions={missingOptions.map((option) => option.name)}
                codeProblem={codeProblem}
                codeGives={checkedCode === code ? codeData?.data.message ?? null : null}
                apiError={apiError}
                onSubmit={handleSubmit}
                onClose={onClose}
                isSubmitting={createOrder.isPending}
                reorderData={reorderData ?? null}
              />
            </>
          )}
        </div>
      </div>
    </div>
  )
}

export default OrderModal
