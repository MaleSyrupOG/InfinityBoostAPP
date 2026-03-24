import { useState, useEffect, useRef } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router'
import { Service, ServiceOption, ChoiceItem, ordersApi, marketingApi, customerApi, CreateOrderData, SavedCharacter, UpdateCharacterData } from '../services/api'
import { getStoredReferralCode } from '../hooks/useReferral'
import { useAuth } from '../context/AuthContext'
import type { Region } from '../types/region'
import { getRegionPrice } from '../types/region'
import { AxiosError } from 'axios'
import { WOW_CLASSES } from '../utils/wow-constants'
import { lockScroll, unlockScroll } from './admin/shared/scrollLock'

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

interface FormErrors {
  character_name?: string
  character_realm?: string
  faction?: string
  [key: string]: string | undefined
}

function getSelectChoices(choices: ServiceOption['choices']): ChoiceItem[] {
  if (!choices) return []
  if (Array.isArray(choices)) return choices
  if ('items' in choices && Array.isArray(choices.items)) return choices.items
  return []
}

function OrderModal({ service, region, isOpen, onClose, reorderData }: OrderModalProps) {
  const { isAuthenticated } = useAuth()
  const queryClient = useQueryClient()
  const navigate = useNavigate()

  const [formData, setFormData] = useState({
    character_name: '',
    character_realm: '',
    character_class: '',
    faction: 'alliance' as 'alliance' | 'horde',
    notes: '',
    referral_code: '',
    selected_options: {} as Record<string, unknown>,
  })
  const [errors, setErrors] = useState<FormErrors>({})
  const [orderNumber, setOrderNumber] = useState<string | null>(null)
  const [verificationCode, setVerificationCode] = useState<string | null>(null)
  const [codeCopied, setCodeCopied] = useState(false)
  const [orderDetails, setOrderDetails] = useState<{
    character_name: string
    character_realm: string
    faction: string
    total_gold: number
    loyalty_discount_display?: string | null
  } | null>(null)
  const [useAffiliateBalance, setUseAffiliateBalance] = useState(false)
  const [useLoyaltyBalance, setUseLoyaltyBalance] = useState(false)
  const [apiError, setApiError] = useState<string | null>(null)
  const [selectedCharacterId, setSelectedCharacterId] = useState<string | null>(null)
  const [selectedCharacterSnapshot, setSelectedCharacterSnapshot] = useState<SavedCharacter | null>(null)
  const [showUpdatePrompt, setShowUpdatePrompt] = useState(false)
  const updatePromptYesRef = useRef<HTMLButtonElement>(null)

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

  useEffect(() => {
    const storedCode = getStoredReferralCode()
    if (storedCode) {
      setFormData(prev => ({ ...prev, referral_code: storedCode }))
    }
  }, [])

  useEffect(() => {
    if (showUpdatePrompt && updatePromptYesRef.current) {
      updatePromptYesRef.current.focus()
    }
  }, [showUpdatePrompt])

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
    }
  }, [isOpen])

  // Pre-fill form from reorder data when modal opens
  useEffect(() => {
    if (!isOpen || !reorderData) return
    setFormData({
      character_name: reorderData.character_name,
      character_realm: reorderData.character_realm,
      character_class: reorderData.character_class || '',
      faction: reorderData.faction,
      notes: reorderData.notes || '',
      referral_code: getStoredReferralCode() || '',
      selected_options: reorderData.selected_options || {},
    })
  }, [isOpen, reorderData])

  // Lock body scroll while modal is open
  useEffect(() => {
    if (!isOpen) return
    lockScroll()
    return () => unlockScroll()
  }, [isOpen])

  const createOrder = useMutation({
    mutationFn: (data: CreateOrderData) => ordersApi.create(data),
    onSuccess: (response) => {
      setOrderNumber(response.data.order_number)
      setVerificationCode(response.data.verification_code)
      setOrderDetails({
        character_name: formData.character_name,
        character_realm: formData.character_realm,
        faction: formData.faction,
        total_gold: response.data.total_gold,
        loyalty_discount_display: response.data.loyalty_discount_display,
      })
      queryClient.invalidateQueries({ queryKey: ['customer-orders'] })
      queryClient.invalidateQueries({ queryKey: ['orders'] })
      queryClient.invalidateQueries({ queryKey: ['my-orders'] })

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
        const submittedName = formData.character_name.trim().toLowerCase()
        const submittedRealm = formData.character_realm.trim().toLowerCase()
        const submittedRegion = region.toLowerCase()
        const alreadyExists = savedCharacters.some(
          c => c.name.toLowerCase() === submittedName
            && c.realm.toLowerCase() === submittedRealm
            && c.region.toLowerCase() === submittedRegion
        )
        if (!alreadyExists) {
          customerApi.createCharacter({
            name: formData.character_name.trim(),
            realm: formData.character_realm.trim(),
            region: region,
            faction: formData.faction,
            character_class: formData.character_class || undefined,
          }).then(() => {
            queryClient.invalidateQueries({ queryKey: ['saved-characters'] })
          }).catch((err) => {
            console.error('Failed to auto-save character:', err)
          })
        }
      }
    },
    onError: (error: AxiosError<{ detail?: string }>) => {
      const detail = error.response?.data?.detail
      setApiError(detail || 'Failed to create order. Please try again.')
    },
  })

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

    // Validate required service options
    for (const option of service.options) {
      if (option.is_required && !formData.selected_options[option.name]) {
        newErrors[`option_${option.name}`] = `${option.name} is required`
      }
    }

    setErrors(newErrors)

    if (Object.keys(newErrors).length > 0) {
      // Focus the first field with an error, in DOM order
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

    if (!validateForm()) return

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
      referral_code: formData.referral_code || undefined,
      use_affiliate_balance: useAffiliateBalance,
      use_loyalty_balance: useLoyaltyBalance,
      reorder_from_id: reorderData?.reorder_from_id,
    })
  }

  const handleOptionChange = (optionName: string, value: unknown) => {
    setFormData(prev => ({
      ...prev,
      selected_options: { ...prev.selected_options, [optionName]: value },
    }))
    // Clear option error on change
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
    // Clear field error on change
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

  const formatGold = (amount: number) => amount.toLocaleString()

  const basePrice = getRegionPrice(service, region)
  const discountAmount = useAffiliateBalance ? Math.min(affiliateBalance, basePrice) : 0
  const afterAffiliatePrice = basePrice - discountAmount
  const loyaltyBalanceDiscount = useLoyaltyBalance ? Math.min(loyaltyBalance, afterAffiliatePrice) : 0
  const afterLoyaltyBalance = afterAffiliatePrice - loyaltyBalanceDiscount
  const loyaltyDiscountGold = loyaltyDiscount > 0 ? Math.floor(afterLoyaltyBalance * loyaltyDiscount / 100) : 0
  const finalPrice = Math.max(0, afterLoyaltyBalance - loyaltyDiscountGold)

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
            /* Success / Confirmation State */
            <div className="text-center">
              <div className="text-5xl sm:text-6xl mb-4">✅</div>
              <h2 id="order-modal-title" className="text-xl sm:text-2xl font-bold mb-2">Order Created!</h2>
              <p className="text-sm sm:text-base text-gray-400 mb-4">
                Your order number is:
              </p>
              <div className="bg-wow-accent text-wow-gold text-xl sm:text-2xl font-bold py-3 px-4 sm:px-6 rounded mb-4">
                {orderNumber}
              </div>

              {/* Verification Code Display */}
              {verificationCode && (
                <div className="bg-gray-800 rounded p-3 sm:p-4 mb-6" aria-label="Payment verification code">
                  <p className="text-xs text-gray-400 mb-2">Payment Verification Code:</p>
                  <div className="flex items-center justify-center gap-2">
                    <span className="font-mono text-wow-gold text-lg tracking-wider">
                      {verificationCode}
                    </span>
                    <button
                      onClick={async () => {
                        try {
                          await navigator.clipboard.writeText(verificationCode)
                          setCodeCopied(true)
                          setTimeout(() => setCodeCopied(false), 2000)
                        } catch {
                          // Clipboard API unavailable — user can still manually select the code
                        }
                      }}
                      className="p-1.5 rounded hover:bg-wow-bg/50 transition-colors min-w-[44px] min-h-[44px] flex items-center justify-center"
                      aria-label="Copy verification code"
                      title={codeCopied ? 'Copied!' : 'Copy to clipboard'}
                    >
                      {codeCopied ? (
                        <svg className="w-5 h-5 text-green-400" fill="none" viewBox="0 0 24 24" stroke="currentColor" aria-hidden="true">
                          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 13l4 4L19 7" />
                        </svg>
                      ) : (
                        <svg className="w-5 h-5 text-gray-400" fill="none" viewBox="0 0 24 24" stroke="currentColor" aria-hidden="true">
                          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M8 16H6a2 2 0 01-2-2V6a2 2 0 012-2h8a2 2 0 012 2v2m-6 12h8a2 2 0 002-2v-8a2 2 0 00-2-2h-8a2 2 0 00-2 2v8a2 2 0 002 2z" />
                        </svg>
                      )}
                    </button>
                  </div>
                  <span className="sr-only" aria-live="polite">
                    {codeCopied ? 'Copied to clipboard' : ''}
                  </span>
                </div>
              )}

              {/* Character Details Summary */}
              <div className="text-left bg-gray-800 rounded p-3 sm:p-4 mb-4">
                <h3 className="font-bold mb-2 text-sm sm:text-base">Order Summary</h3>
                <dl className="space-y-1 text-sm">
                  <div className="flex justify-between">
                    <dt className="text-gray-400">Service:</dt>
                    <dd className="text-white">{service.name}</dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-gray-400">Character:</dt>
                    <dd className="text-white">{orderDetails.character_name}</dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-gray-400">Realm:</dt>
                    <dd className="text-white">{orderDetails.character_realm}</dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-gray-400">Faction:</dt>
                    <dd className={orderDetails.faction === 'alliance' ? 'text-blue-400' : 'text-red-400'}>
                      {orderDetails.faction === 'alliance' ? 'Alliance' : 'Horde'}
                    </dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-gray-400">Region:</dt>
                    <dd className="text-white">{region.toUpperCase()}</dd>
                  </div>
                  <div className="flex justify-between font-bold mt-2 pt-2 border-t border-gray-700">
                    <dt className="text-gray-400">Total Gold:</dt>
                    <dd className="text-wow-gold">{formatGold(orderDetails.total_gold)}g</dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-gray-400">Status:</dt>
                    <dd className="text-yellow-400">PENDING</dd>
                  </div>
                </dl>
              </div>

              {/* Payment Instructions */}
              <div className="text-left bg-gray-800 rounded p-3 sm:p-4 mb-6">
                <h3 className="font-bold mb-2 text-sm sm:text-base">How to Pay:</h3>
                <ol className="list-decimal list-inside text-gray-300 space-y-2 text-sm sm:text-base">
                  <li>Open World of Warcraft and log into your character</li>
                  <li>Check your Discord payment ticket for the designated trade character</li>
                  <li>Trade <span className="text-wow-gold">{formatGold(orderDetails.total_gold)}g</span> to our designated character</li>
                  <li>Whisper your verification code <span className="font-mono text-wow-gold">{verificationCode}</span> during the trade</li>
                  <li>Return here and mark your payment as submitted on the <a href={`/lookup?order=${orderNumber}`} className="text-blue-400 hover:underline">Order Lookup</a> page</li>
                  <li>An admin will verify and confirm your payment</li>
                </ol>
                {(discountAmount > 0 || orderDetails.loyalty_discount_display) && (
                  <div className="mt-3 pt-3 border-t border-gray-700 text-green-400 text-sm space-y-1">
                    {discountAmount > 0 && (
                      <div>Affiliate balance discount applied: -{formatGold(discountAmount)}g</div>
                    )}
                    {orderDetails.loyalty_discount_display && (
                      <div>Loyalty discount: {orderDetails.loyalty_discount_display}</div>
                    )}
                  </div>
                )}
                <div className="mt-3 pt-3 border-t border-gray-700">
                  <div className="flex justify-between text-sm">
                    <span className="text-gray-400">Amount Due:</span>
                    <span className="text-wow-gold font-bold">{formatGold(orderDetails.total_gold)}g</span>
                  </div>
                </div>
              </div>

              {/* Update Saved Character Prompt (AC #4) */}
              {showUpdatePrompt && (
                <div
                  className="bg-wow-accent border border-wow-gold/30 rounded-lg p-4 mb-4"
                  role="alertdialog"
                  aria-label="Update saved character"
                  onKeyDown={(e) => {
                    if (e.key === 'Tab') {
                      const focusable = e.currentTarget.querySelectorAll<HTMLElement>('button')
                      if (focusable.length === 0) return
                      const first = focusable[0]
                      const last = focusable[focusable.length - 1]
                      if (e.shiftKey && document.activeElement === first) {
                        e.preventDefault()
                        last.focus()
                      } else if (!e.shiftKey && document.activeElement === last) {
                        e.preventDefault()
                        first.focus()
                      }
                    }
                  }}
                >
                  <p className="text-sm font-medium mb-3">
                    You modified your saved character. Update the saved profile with the new values?
                  </p>
                  <div className="flex gap-3">
                    <button
                      ref={updatePromptYesRef}
                      onClick={handleUpdateCharacterYes}
                      className="btn-primary flex-1 min-h-[44px] text-sm"
                      aria-label="Yes, update saved character"
                    >
                      Yes, Update
                    </button>
                    <button
                      onClick={handleUpdateCharacterNo}
                      className="btn-secondary flex-1 min-h-[44px] text-sm"
                      aria-label="No, keep original saved character"
                    >
                      No, Keep Original
                    </button>
                  </div>
                </div>
              )}

              <div className="flex flex-col sm:flex-row gap-3">
                <button
                  onClick={() => navigate('/dashboard?tab=orders')}
                  className="btn-primary flex-1 min-h-[44px]"
                >
                  View My Orders
                </button>
                <button onClick={onClose} className="btn-secondary flex-1 min-h-[44px]">
                  Close
                </button>
              </div>
            </div>
          ) : (
            /* Order Form */
            <>
              <div className="flex items-center justify-between mb-4 sm:mb-6">
                <h2 id="order-modal-title" className="text-lg sm:text-xl font-bold">Place Order</h2>
                <button
                  onClick={onClose}
                  className="text-gray-400 hover:text-white p-2 min-w-[44px] min-h-[44px] flex items-center justify-center"
                  aria-label="Close order form"
                >
                  ✕
                </button>
              </div>

              {/* Reorder Info Banner */}
              {reorderData && (
                <div className="bg-blue-500/10 border border-blue-500/30 rounded-lg p-3 mb-4 text-sm text-blue-300" data-testid="reorder-banner">
                  Reordering from order {reorderData.order_number}. Prices reflect current rates.
                </div>
              )}

              {/* Service Summary */}
              <div className="bg-wow-accent rounded p-3 sm:p-4 mb-4 sm:mb-6">
                <h3 className="font-bold text-sm sm:text-base">{service.name}</h3>
                <p className="text-xs sm:text-sm text-gray-400">{service.description}</p>
                <div className="mt-2">
                  {(discountAmount > 0 || loyaltyBalanceDiscount > 0 || loyaltyDiscountGold > 0) ? (
                    <div className="flex items-center gap-2">
                      <span className="text-gray-500 line-through text-sm">{formatGold(basePrice)}g</span>
                      <span className="text-wow-gold text-lg sm:text-xl font-bold">{formatGold(finalPrice)}g</span>
                    </div>
                  ) : (
                    <div className="text-wow-gold text-lg sm:text-xl font-bold">
                      {formatGold(basePrice)}g ({region.toUpperCase()})
                    </div>
                  )}
                </div>
              </div>

              {/* Affiliate Balance Discount Option */}
              {hasAffiliateBalance && isAuthenticated && (
                <div className="bg-green-500/10 border border-green-500/30 rounded-lg p-3 sm:p-4 mb-4">
                  <div className="flex items-center justify-between gap-3">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                        <span className="text-green-400 font-medium text-sm sm:text-base">Use Affiliate Balance</span>
                        <span className="text-xs bg-green-500/20 text-green-400 px-2 py-0.5 rounded whitespace-nowrap">
                          {formatGold(affiliateBalance)}g available
                        </span>
                      </div>
                      <p className="text-xs text-gray-400 mt-1">
                        Apply your affiliate earnings as a discount
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => setUseAffiliateBalance(!useAffiliateBalance)}
                      role="switch"
                      aria-checked={useAffiliateBalance}
                      aria-label="Toggle affiliate balance discount"
                      className={`relative w-11 h-6 rounded-full transition-colors duration-200 flex-shrink-0 ${
                        useAffiliateBalance ? 'bg-green-500' : 'bg-gray-700'
                      }`}
                    >
                      <span
                        className={`pointer-events-none absolute top-1 w-4 h-4 rounded-full bg-white shadow-md transition-transform duration-200 ${
                          useAffiliateBalance ? 'translate-x-5' : 'translate-x-1'
                        }`}
                      />
                    </button>
                  </div>
                  {useAffiliateBalance && discountAmount > 0 && (
                    <div className="mt-2 pt-2 border-t border-green-500/20 text-sm">
                      <div className="flex justify-between text-gray-400">
                        <span>Original price:</span>
                        <span>{formatGold(basePrice)}g</span>
                      </div>
                      <div className="flex justify-between text-green-400">
                        <span>Affiliate credit:</span>
                        <span>-{formatGold(discountAmount)}g</span>
                      </div>
                      {loyaltyBalanceDiscount > 0 && (
                        <div className="flex justify-between text-purple-400">
                          <span>Milestone balance:</span>
                          <span>-{formatGold(loyaltyBalanceDiscount)}g</span>
                        </div>
                      )}
                      {loyaltyDiscountGold > 0 && (
                        <div className="flex justify-between text-green-400">
                          <span>{loyaltyTierDisplay} discount ({loyaltyDiscount}%):</span>
                          <span>-{formatGold(loyaltyDiscountGold)}g</span>
                        </div>
                      )}
                      <div className="flex justify-between font-bold text-wow-gold mt-1">
                        <span>You pay:</span>
                        <span>{formatGold(finalPrice)}g</span>
                      </div>
                    </div>
                  )}
                </div>
              )}

              {/* Loyalty Balance (Milestone Bonus Gold) */}
              {hasLoyaltyBalance && isAuthenticated && (
                <div className="bg-purple-500/10 border border-purple-500/30 rounded-lg p-3 sm:p-4 mb-4">
                  <div className="flex items-center justify-between gap-3">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                        <span className="text-purple-400 font-medium text-sm sm:text-base">Use Milestone Balance</span>
                        <span className="text-xs bg-purple-500/20 text-purple-400 px-2 py-0.5 rounded whitespace-nowrap">
                          {formatGold(loyaltyBalance)}g available
                        </span>
                      </div>
                      <p className="text-xs text-gray-400 mt-1">
                        Apply your milestone gold bonuses as a discount
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => setUseLoyaltyBalance(!useLoyaltyBalance)}
                      role="switch"
                      aria-checked={useLoyaltyBalance}
                      aria-label="Toggle milestone balance discount"
                      className={`relative w-11 h-6 rounded-full transition-colors duration-200 flex-shrink-0 ${
                        useLoyaltyBalance ? 'bg-purple-500' : 'bg-gray-700'
                      }`}
                    >
                      <span
                        className={`pointer-events-none absolute top-1 w-4 h-4 rounded-full bg-white shadow-md transition-transform duration-200 ${
                          useLoyaltyBalance ? 'translate-x-5' : 'translate-x-1'
                        }`}
                      />
                    </button>
                  </div>
                </div>
              )}

              {/* Price Breakdown (shown when any discount is active and affiliate toggle is off) */}
              {(loyaltyBalanceDiscount > 0 || loyaltyDiscountGold > 0) && !useAffiliateBalance && (
                <div className="bg-green-500/10 border border-green-500/30 rounded-lg p-3 mb-4 text-sm">
                  <div className="flex justify-between text-gray-400">
                    <span>Service price:</span>
                    <span>{formatGold(basePrice)}g</span>
                  </div>
                  {loyaltyBalanceDiscount > 0 && (
                    <div className="flex justify-between text-purple-400">
                      <span>Milestone balance:</span>
                      <span>-{formatGold(loyaltyBalanceDiscount)}g</span>
                    </div>
                  )}
                  {loyaltyDiscountGold > 0 && (
                    <div className="flex justify-between text-green-400">
                      <span>{loyaltyTierDisplay} discount ({loyaltyDiscount}%):</span>
                      <span>-{formatGold(loyaltyDiscountGold)}g</span>
                    </div>
                  )}
                  <div className="flex justify-between font-bold text-wow-gold mt-1">
                    <span>You pay:</span>
                    <span>{formatGold(finalPrice)}g</span>
                  </div>
                </div>
              )}

              <form onSubmit={handleSubmit} className="space-y-4" noValidate>
                {/* Saved Character Selector */}
                {isAuthenticated && savedCharacters.length > 0 && (
                  <div>
                    <label htmlFor="order-saved-character" className="block text-sm font-medium mb-1">
                      Saved Character
                    </label>
                    <select
                      id="order-saved-character"
                      aria-label="Select saved character"
                      className="input w-full min-h-[44px]"
                      value={selectedCharacterId || ''}
                      onChange={(e) => handleCharacterSelect(e.target.value)}
                    >
                      <option value="">New Character</option>
                      {savedCharacters.map((char) => (
                        <option key={char.id} value={char.id}>
                          {char.name} - {char.realm} ({char.region.toUpperCase()})
                          {char.is_default ? ' ★' : ''}
                        </option>
                      ))}
                    </select>
                    {selectedCharacterId && selectedCharacterSnapshot &&
                      selectedCharacterSnapshot.region !== region && (
                      <p className="text-xs text-yellow-400 mt-1">
                        Note: This character is on {selectedCharacterSnapshot.region.toUpperCase()} but you are viewing {region.toUpperCase()} prices.
                      </p>
                    )}
                  </div>
                )}

                {/* Character Name */}
                <div>
                  <label htmlFor="order-character-name" className="block text-sm font-medium mb-1">
                    Character Name <span className="text-red-400">*</span>
                  </label>
                  <input
                    id="order-character-name"
                    type="text"
                    aria-required="true"
                    aria-invalid={!!errors.character_name}
                    aria-describedby={errors.character_name ? 'error-character-name' : undefined}
                    className={`input w-full min-h-[44px] ${errors.character_name ? 'border-red-500' : ''}`}
                    value={formData.character_name}
                    onChange={(e) => handleFieldChange('character_name', e.target.value)}
                    placeholder="Your character name"
                    maxLength={50}
                  />
                  {errors.character_name && (
                    <span id="error-character-name" className="text-red-400 text-xs mt-1 flex items-center gap-1" role="alert">
                      <span aria-hidden="true">⚠</span> {errors.character_name}
                    </span>
                  )}
                </div>

                {/* Realm */}
                <div>
                  <label htmlFor="order-realm" className="block text-sm font-medium mb-1">
                    Realm <span className="text-red-400">*</span>
                  </label>
                  <input
                    id="order-realm"
                    type="text"
                    aria-required="true"
                    aria-invalid={!!errors.character_realm}
                    aria-describedby={errors.character_realm ? 'error-character-realm' : undefined}
                    className={`input w-full min-h-[44px] ${errors.character_realm ? 'border-red-500' : ''}`}
                    value={formData.character_realm}
                    onChange={(e) => handleFieldChange('character_realm', e.target.value)}
                    placeholder="e.g., Illidan, Ragnaros"
                    maxLength={50}
                  />
                  {errors.character_realm && (
                    <span id="error-character-realm" className="text-red-400 text-xs mt-1 flex items-center gap-1" role="alert">
                      <span aria-hidden="true">⚠</span> {errors.character_realm}
                    </span>
                  )}
                </div>

                {/* Class */}
                <div>
                  <label htmlFor="order-class" className="block text-sm font-medium mb-1">
                    Class (Optional)
                  </label>
                  <select
                    id="order-class"
                    className="select w-full min-h-[44px]"
                    value={formData.character_class}
                    onChange={(e) => handleFieldChange('character_class', e.target.value)}
                  >
                    <option value="">Select class...</option>
                    {WOW_CLASSES.map((cls) => (
                      <option key={cls} value={cls.toLowerCase().replace(/ /g, '_')}>
                        {cls}
                      </option>
                    ))}
                  </select>
                </div>

                {/* Faction */}
                <fieldset
                  id="order-faction"
                  tabIndex={-1}
                  aria-required="true"
                  aria-invalid={!!errors.faction}
                  aria-describedby={errors.faction ? 'error-faction' : undefined}
                >
                  <legend className="block text-sm font-medium mb-1">
                    Faction <span className="text-red-400">*</span>
                  </legend>
                  <div className="flex space-x-4">
                    <label className="flex items-center space-x-2 cursor-pointer min-h-[44px]">
                      <input
                        type="radio"
                        name="faction"
                        value="alliance"
                        checked={formData.faction === 'alliance'}
                        onChange={() => handleFieldChange('faction', 'alliance')}
                        className="accent-wow-alliance w-5 h-5"
                      />
                      <span className="text-blue-400">Alliance</span>
                    </label>
                    <label className="flex items-center space-x-2 cursor-pointer min-h-[44px]">
                      <input
                        type="radio"
                        name="faction"
                        value="horde"
                        checked={formData.faction === 'horde'}
                        onChange={() => handleFieldChange('faction', 'horde')}
                        className="accent-red-500 w-5 h-5"
                      />
                      <span className="text-red-400">Horde</span>
                    </label>
                  </div>
                  {errors.faction && (
                    <span id="error-faction" className="text-red-400 text-xs mt-1 flex items-center gap-1" role="alert">
                      <span aria-hidden="true">⚠</span> {errors.faction}
                    </span>
                  )}
                </fieldset>

                {/* Service-Specific Options */}
                {service.options.length > 0 && (
                  <div className="space-y-3 border-t border-gray-700 pt-4">
                    <h3 className="text-sm font-medium text-gray-300">Service Options</h3>
                    {service.options
                      .sort((a, b) => a.sort_order - b.sort_order)
                      .map((option) => {
                        const optionError = errors[`option_${option.name}`]
                        const optionId = `order-option-${option.name}`

                        if (option.option_type === 'select') {
                          const choices = getSelectChoices(option.choices)
                          return (
                            <div key={option.id}>
                              <label htmlFor={optionId} className="block text-sm font-medium mb-1">
                                {option.name} {option.is_required && <span className="text-red-400">*</span>}
                              </label>
                              <select
                                id={optionId}
                                aria-required={option.is_required}
                                aria-invalid={!!optionError}
                                aria-describedby={optionError ? `error-option-${option.name}` : undefined}
                                className={`select w-full min-h-[44px] ${optionError ? 'border-red-500' : ''}`}
                                value={(formData.selected_options[option.name] as string) || ''}
                                onChange={(e) => handleOptionChange(option.name, e.target.value)}
                              >
                                <option value="">Select {option.name}...</option>
                                {choices.map((choice) => (
                                  <option key={choice.value} value={choice.value}>
                                    {choice.label}
                                    {choice.price_modifier !== 0 && ` (${choice.price_modifier > 0 ? '+' : ''}${choice.price_modifier}g)`}
                                  </option>
                                ))}
                              </select>
                              {optionError && (
                                <span id={`error-option-${option.name}`} className="text-red-400 text-xs mt-1 flex items-center gap-1" role="alert">
                                  <span aria-hidden="true">⚠</span> {optionError}
                                </span>
                              )}
                            </div>
                          )
                        }

                        if (option.option_type === 'number') {
                          return (
                            <div key={option.id}>
                              <label htmlFor={optionId} className="block text-sm font-medium mb-1">
                                {option.name} {option.is_required && <span className="text-red-400">*</span>}
                                {option.price_per_unit !== null && (
                                  <span className="text-xs text-wow-gold ml-1">({formatGold(option.price_per_unit)}g per unit)</span>
                                )}
                              </label>
                              <input
                                id={optionId}
                                type="number"
                                aria-required={option.is_required}
                                aria-invalid={!!optionError}
                                aria-describedby={optionError ? `error-option-${option.name}` : undefined}
                                className={`input w-full min-h-[44px] ${optionError ? 'border-red-500' : ''}`}
                                value={(formData.selected_options[option.name] as number) || ''}
                                onChange={(e) => handleOptionChange(option.name, e.target.value ? Number(e.target.value) : undefined)}
                                min={option.min_value ?? undefined}
                                max={option.max_value ?? undefined}
                                placeholder={
                                  option.min_value !== null && option.max_value !== null
                                    ? `${option.min_value} - ${option.max_value}`
                                    : `Enter ${option.name}`
                                }
                              />
                              {optionError && (
                                <span id={`error-option-${option.name}`} className="text-red-400 text-xs mt-1 flex items-center gap-1" role="alert">
                                  <span aria-hidden="true">⚠</span> {optionError}
                                </span>
                              )}
                            </div>
                          )
                        }

                        if (option.option_type === 'boolean') {
                          return (
                            <div key={option.id}>
                              <label className="flex items-center space-x-3 cursor-pointer min-h-[44px]">
                                <input
                                  type="checkbox"
                                  className="w-5 h-5 accent-wow-gold"
                                  checked={!!formData.selected_options[option.name]}
                                  onChange={(e) => handleOptionChange(option.name, e.target.checked)}
                                />
                                <span className="text-sm font-medium">
                                  {option.name}
                                  {option.boolean_price !== null && (
                                    <span className="text-wow-gold ml-1">(+{formatGold(option.boolean_price)}g)</span>
                                  )}
                                </span>
                              </label>
                            </div>
                          )
                        }

                        return null
                      })}
                  </div>
                )}

                {/* Notes */}
                <div>
                  <label htmlFor="order-notes" className="block text-sm font-medium mb-1">
                    Additional Notes
                  </label>
                  <textarea
                    id="order-notes"
                    className="input w-full min-h-[80px]"
                    value={formData.notes}
                    onChange={(e) => handleFieldChange('notes', e.target.value)}
                    placeholder="Any special requests or information..."
                    maxLength={2000}
                  />
                </div>

                {/* Referral Code */}
                <div>
                  <label htmlFor="order-referral" className="block text-sm font-medium mb-1">
                    Referral Code (Optional)
                  </label>
                  <input
                    id="order-referral"
                    type="text"
                    className="input w-full min-h-[44px]"
                    value={formData.referral_code}
                    onChange={(e) => handleFieldChange('referral_code', e.target.value.toUpperCase())}
                    placeholder="Enter referral code if you have one"
                    maxLength={20}
                  />
                  <p className="text-xs text-gray-500 mt-1">
                    Got a referral code from a friend? Enter it here!
                  </p>
                </div>

                {/* API Error */}
                {apiError && (
                  <div className="bg-red-500/20 border border-red-500 rounded p-3 text-red-400 text-sm" role="alert">
                    {apiError}
                  </div>
                )}

                {/* Submit Buttons */}
                <div className="flex flex-col sm:flex-row gap-3 pt-4">
                  <button
                    type="button"
                    onClick={onClose}
                    className="btn-secondary flex-1 min-h-[44px]"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={createOrder.isPending}
                    className="btn-primary flex-1 min-h-[44px]"
                  >
                    {createOrder.isPending ? 'Creating...' : `Order for ${formatGold(finalPrice)}g`}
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
