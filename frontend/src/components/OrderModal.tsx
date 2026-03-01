import { useState, useEffect } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router'
import { Service, ServiceOption, ChoiceItem, ordersApi, marketingApi, CreateOrderData } from '../services/api'
import { getStoredReferralCode } from '../hooks/useReferral'
import { useAuth } from '../context/AuthContext'
import type { Region } from '../types/region'
import { getRegionPrice } from '../types/region'
import { AxiosError } from 'axios'

interface OrderModalProps {
  service: Service
  region: Region
  isOpen: boolean
  onClose: () => void
}

interface FormErrors {
  character_name?: string
  character_realm?: string
  faction?: string
  [key: string]: string | undefined
}

const WOW_CLASSES = [
  'Warrior', 'Paladin', 'Hunter', 'Rogue', 'Priest', 'Death Knight',
  'Shaman', 'Mage', 'Warlock', 'Druid', 'Monk', 'Demon Hunter', 'Evoker',
]

function getSelectChoices(choices: ServiceOption['choices']): ChoiceItem[] {
  if (!choices) return []
  if (Array.isArray(choices)) return choices
  if ('items' in choices && Array.isArray(choices.items)) return choices.items
  return []
}

function OrderModal({ service, region, isOpen, onClose }: OrderModalProps) {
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
  const [orderDetails, setOrderDetails] = useState<{
    character_name: string
    character_realm: string
    faction: string
    total_gold: number
  } | null>(null)
  const [useAffiliateBalance, setUseAffiliateBalance] = useState(false)
  const [apiError, setApiError] = useState<string | null>(null)

  const { data: affiliateBalanceData } = useQuery({
    queryKey: ['affiliate-balance'],
    queryFn: () => marketingApi.getAffiliateBalance(),
    enabled: isAuthenticated && isOpen,
  })

  const affiliateBalance = affiliateBalanceData?.data?.balance || 0
  const hasAffiliateBalance = affiliateBalanceData?.data?.has_balance || false

  useEffect(() => {
    const storedCode = getStoredReferralCode()
    if (storedCode) {
      setFormData(prev => ({ ...prev, referral_code: storedCode }))
    }
  }, [])

  useEffect(() => {
    if (!isOpen) {
      setOrderNumber(null)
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
      setErrors({})
      setApiError(null)
    }
  }, [isOpen])

  const createOrder = useMutation({
    mutationFn: (data: CreateOrderData) => ordersApi.create(data),
    onSuccess: (response) => {
      setOrderNumber(response.data.order_number)
      setOrderDetails({
        character_name: formData.character_name,
        character_realm: formData.character_realm,
        faction: formData.faction,
        total_gold: response.data.total_gold,
      })
      queryClient.invalidateQueries({ queryKey: ['customer-orders'] })
      queryClient.invalidateQueries({ queryKey: ['orders'] })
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

  const formatGold = (amount: number) => amount.toLocaleString()

  const basePrice = getRegionPrice(service, region)
  const discountAmount = useAffiliateBalance ? Math.min(affiliateBalance, basePrice) : 0
  const finalPrice = basePrice - discountAmount

  if (!isOpen) return null

  return (
    <div
      className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-3 sm:p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="order-modal-title"
    >
      <div className="bg-wow-card rounded-lg max-w-md w-full max-h-[90vh] overflow-y-auto">
        <div className="p-4 sm:p-6">
          {orderNumber && orderDetails ? (
            /* Success / Confirmation State */
            <div className="text-center">
              <div className="text-5xl sm:text-6xl mb-4">✅</div>
              <h2 id="order-modal-title" className="text-xl sm:text-2xl font-bold mb-2">Order Created!</h2>
              <p className="text-sm sm:text-base text-gray-400 mb-4">
                Your order number is:
              </p>
              <div className="bg-wow-accent text-wow-gold text-xl sm:text-2xl font-bold py-3 px-4 sm:px-6 rounded mb-6">
                {orderNumber}
              </div>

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

              {/* Next Steps */}
              <div className="text-left bg-gray-800 rounded p-3 sm:p-4 mb-6">
                <h3 className="font-bold mb-2 text-sm sm:text-base">Next Steps:</h3>
                <ol className="list-decimal list-inside text-gray-300 space-y-2 text-sm sm:text-base">
                  <li>Join our Discord server</li>
                  <li>A staff member will contact you</li>
                  <li>Trade <span className="text-wow-gold">{formatGold(orderDetails.total_gold)}g</span> to our character</li>
                  <li>Your boost will begin!</li>
                </ol>
                {discountAmount > 0 && (
                  <div className="mt-3 pt-3 border-t border-gray-700 text-green-400 text-sm">
                    Affiliate balance discount applied: -{formatGold(discountAmount)}g
                  </div>
                )}
              </div>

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

              {/* Service Summary */}
              <div className="bg-wow-accent rounded p-3 sm:p-4 mb-4 sm:mb-6">
                <h3 className="font-bold text-sm sm:text-base">{service.name}</h3>
                <p className="text-xs sm:text-sm text-gray-400">{service.description}</p>
                <div className="mt-2">
                  {discountAmount > 0 ? (
                    <div className="flex items-center gap-2">
                      <span className="text-gray-500 line-through text-sm">{formatGold(basePrice)}g</span>
                      <span className="text-wow-gold text-lg sm:text-xl font-bold">{formatGold(finalPrice)}g</span>
                      <span className="text-green-400 text-xs bg-green-500/20 px-2 py-0.5 rounded">
                        -{formatGold(discountAmount)}g
                      </span>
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
                  <div className="flex items-center justify-between">
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="text-green-400 font-medium text-sm sm:text-base">Use Affiliate Balance</span>
                        <span className="text-xs bg-green-500/20 text-green-400 px-2 py-0.5 rounded">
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
                      className={`relative w-12 h-6 rounded-full transition-colors duration-200 flex-shrink-0 ${
                        useAffiliateBalance ? 'bg-green-500' : 'bg-gray-700'
                      }`}
                    >
                      <span
                        className={`pointer-events-none absolute top-1 w-4 h-4 rounded-full bg-white shadow-md transition-transform duration-200 ${
                          useAffiliateBalance ? 'translate-x-7' : 'translate-x-1'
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
                        <span>Discount:</span>
                        <span>-{formatGold(discountAmount)}g</span>
                      </div>
                      <div className="flex justify-between font-bold text-wow-gold mt-1">
                        <span>You pay:</span>
                        <span>{formatGold(finalPrice)}g</span>
                      </div>
                    </div>
                  )}
                </div>
              )}

              <form onSubmit={handleSubmit} className="space-y-4" noValidate>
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
                      <option key={cls} value={cls.toLowerCase().replace(' ', '_')}>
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
