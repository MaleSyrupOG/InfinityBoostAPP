import { formatGold } from '../../utils/format'
import { useState, useMemo } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { servicesApi, adminApi } from '../../services/api'
import type { Service, AdminCreateOrderData } from '../../services/api'
import { SlidePanel, useToast } from './shared'
import { useBoosterEarningsRate, calculatePayout } from '../../hooks/useConfig'

interface CreateOrderModalProps {
  isOpen: boolean
  onClose: () => void
}

const VALID_ROLES = ['tank', 'healer', 'mdps', 'rdps'] as const
const ROLE_LABELS: Record<string, string> = {
  tank: 'Tank',
  healer: 'Healer',
  mdps: 'Melee DPS',
  rdps: 'Ranged DPS',
}

export default function CreateOrderModal({ isOpen, onClose }: CreateOrderModalProps) {
  const queryClient = useQueryClient()
  const { addToast } = useToast()
  const earningsRate = useBoosterEarningsRate()

  // Form state
  const [customerDiscordId, setCustomerDiscordId] = useState('')
  const [serviceId, setServiceId] = useState('')
  const [totalGold, setTotalGold] = useState('')
  const [characterName, setCharacterName] = useState('')
  const [characterRealm, setCharacterRealm] = useState('')
  const [characterClass, setCharacterClass] = useState('')
  const [faction, setFaction] = useState<'horde' | 'alliance'>('horde')
  const [region, setRegion] = useState<'eu' | 'us' | 'kr' | 'tw'>('eu')
  const [notes, setNotes] = useState('')
  const [isMultiBooster, setIsMultiBooster] = useState(false)
  const [roleSlots, setRoleSlots] = useState<Record<string, number>>({
    tank: 0,
    healer: 0,
    mdps: 0,
    rdps: 0,
  })

  // Services query
  const { data: servicesData } = useQuery({
    queryKey: ['services-all'],
    queryFn: () => servicesApi.listAll(),
    enabled: isOpen,
  })
  const services: Service[] = servicesData?.data ?? []
  const activeServices = services.filter((s) => s.is_active)

  // Computed values
  const totalSlots = useMemo(
    () => Object.values(roleSlots).reduce((sum, n) => sum + n, 0),
    [roleSlots],
  )

  const goldNum = parseInt(totalGold) || 0
  const requiredBoosters = isMultiBooster ? totalSlots : 1
  const payoutPerBooster = requiredBoosters > 0
    ? calculatePayout(goldNum, earningsRate, requiredBoosters)
    : 0

  // Build role template (only non-zero roles)
  const roleTemplate = useMemo(() => {
    if (!isMultiBooster) return null
    const template: Record<string, number> = {}
    for (const [role, count] of Object.entries(roleSlots)) {
      if (count > 0) template[role] = count
    }
    return Object.keys(template).length > 0 ? template : null
  }, [isMultiBooster, roleSlots])

  // Validation
  const isValid = useMemo(() => {
    if (!customerDiscordId.trim() || !/^\d+$/.test(customerDiscordId.trim())) return false
    if (!serviceId || !totalGold || goldNum < 1) return false
    if (!characterName.trim() || !characterRealm.trim()) return false
    if (isMultiBooster && totalSlots < 2) return false
    return true
  }, [customerDiscordId, serviceId, totalGold, goldNum, characterName, characterRealm, isMultiBooster, totalSlots])

  // Mutation
  const createMutation = useMutation({
    mutationFn: (data: AdminCreateOrderData) => adminApi.createOrder(data),
    onSuccess: (resp) => {
      const orderNum = resp.data?.order_number ?? 'order'
      queryClient.invalidateQueries({ queryKey: ['admin-orders'] })
      queryClient.invalidateQueries({ queryKey: ['admin-stats'] })
      addToast({ type: 'success', title: `Order ${orderNum} created` })
      resetForm()
      onClose()
    },
    onError: (error: unknown) => {
      const axiosErr = error as { response?: { data?: { detail?: string | Array<{ msg: string }> } } }
      const detail = axiosErr.response?.data?.detail
      const message = Array.isArray(detail)
        ? detail.map((d) => d.msg).join('; ')
        : typeof detail === 'string'
          ? detail
          : (error as Error).message
      addToast({ type: 'error', title: 'Failed to create order', message })
    },
  })

  function resetForm() {
    setCustomerDiscordId('')
    setServiceId('')
    setTotalGold('')
    setCharacterName('')
    setCharacterRealm('')
    setCharacterClass('')
    setFaction('horde')
    setRegion('eu')
    setNotes('')
    setIsMultiBooster(false)
    setRoleSlots({ tank: 0, healer: 0, mdps: 0, rdps: 0 })
  }

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault()
    if (!isValid) return

    const payload: AdminCreateOrderData = {
      service_id: serviceId,
      customer_discord_id: customerDiscordId.trim(),
      total_gold: goldNum,
      character_name: characterName.trim(),
      character_realm: characterRealm.trim(),
      character_class: characterClass.trim() || null,
      faction,
      region,
      notes: notes.trim() || null,
      required_boosters: requiredBoosters,
      role_template_override: roleTemplate,
    }
    createMutation.mutate(payload)
  }

  function updateRoleSlot(role: string, value: number) {
    setRoleSlots((prev) => ({ ...prev, [role]: Math.max(0, Math.min(20, value)) }))
  }

  return (
    <SlidePanel
      isOpen={isOpen}
      onClose={() => { resetForm(); onClose() }}
      title="Create Order"
      width="lg"
      footer={
        <div className="flex gap-2">
          <button
            type="button"
            onClick={() => { resetForm(); onClose() }}
            className="flex-1 text-sm bg-gray-600 hover:bg-gray-700 px-4 py-2 rounded font-medium transition-colors"
          >
            Cancel
          </button>
          <button
            type="submit"
            form="create-order-form"
            disabled={!isValid || createMutation.isPending}
            className="flex-1 text-sm bg-wow-gold text-black px-4 py-2 rounded font-medium hover:bg-wow-gold/80 transition-colors disabled:opacity-50"
          >
            {createMutation.isPending ? 'Creating...' : 'Create Order'}
          </button>
        </div>
      }
    >
      <form id="create-order-form" onSubmit={handleSubmit} className="space-y-5">
        {/* Customer Discord ID */}
        <div>
          <label className="block text-xs text-gray-400 mb-1 uppercase tracking-wider font-semibold">Customer Discord ID *</label>
          <input
            type="text"
            value={customerDiscordId}
            onChange={(e) => setCustomerDiscordId(e.target.value)}
            className="input w-full"
            placeholder="e.g., 123456789012345678"
            required
          />
          {customerDiscordId.trim() && !/^\d+$/.test(customerDiscordId.trim()) && (
            <p className="text-xs text-red-400 mt-1">Discord ID must contain only digits</p>
          )}
        </div>

        {/* Service Selection */}
        <div>
          <label className="block text-xs text-gray-400 mb-1 uppercase tracking-wider font-semibold">Service *</label>
          <select
            value={serviceId}
            onChange={(e) => setServiceId(e.target.value)}
            className="select w-full"
            required
          >
            <option value="">Select a service...</option>
            {activeServices.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name} ({s.category})
              </option>
            ))}
          </select>
        </div>

        {/* Gold Amount */}
        <div>
          <label className="block text-xs text-gray-400 mb-1 uppercase tracking-wider font-semibold">Total Gold *</label>
          <input
            type="number"
            value={totalGold}
            onChange={(e) => setTotalGold(e.target.value)}
            min={1}
            className="input w-full"
            placeholder="e.g., 100000"
            required
          />
        </div>

        {/* Character Details */}
        <div>
          <h3 className="text-xs text-gray-400 mb-2 uppercase tracking-wider font-semibold">Character Details</h3>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs text-gray-400 mb-1">Name *</label>
              <input
                type="text"
                value={characterName}
                onChange={(e) => setCharacterName(e.target.value)}
                className="input w-full"
                placeholder="CharacterName"
                required
              />
            </div>
            <div>
              <label className="block text-xs text-gray-400 mb-1">Realm *</label>
              <input
                type="text"
                value={characterRealm}
                onChange={(e) => setCharacterRealm(e.target.value)}
                className="input w-full"
                placeholder="Silvermoon"
                required
              />
            </div>
            <div>
              <label className="block text-xs text-gray-400 mb-1">Class</label>
              <input
                type="text"
                value={characterClass}
                onChange={(e) => setCharacterClass(e.target.value)}
                className="input w-full"
                placeholder="Warrior"
              />
            </div>
            <div>
              <label className="block text-xs text-gray-400 mb-1">Faction *</label>
              <select
                value={faction}
                onChange={(e) => setFaction(e.target.value as 'horde' | 'alliance')}
                className="select w-full"
              >
                <option value="horde">Horde</option>
                <option value="alliance">Alliance</option>
              </select>
            </div>
          </div>
          <div className="mt-3">
            <label className="block text-xs text-gray-400 mb-1">Region *</label>
            <select
              value={region}
              onChange={(e) => setRegion(e.target.value as 'eu' | 'us' | 'kr' | 'tw')}
              className="select w-full"
            >
              <option value="eu">EU</option>
              <option value="us">US</option>
              <option value="kr">KR</option>
              <option value="tw">TW</option>
            </select>
          </div>
        </div>

        {/* Multi-Booster Toggle */}
        <div className="border border-gray-700 rounded-lg p-4">
          <label className="flex items-center gap-3 cursor-pointer">
            <input
              type="checkbox"
              checked={isMultiBooster}
              onChange={(e) => setIsMultiBooster(e.target.checked)}
              className="w-4 h-4 rounded border-gray-600 bg-gray-800 text-wow-gold focus:ring-wow-gold"
            />
            <span className="text-sm font-medium">Multi-Booster Order</span>
          </label>

          {isMultiBooster && (
            <div className="mt-4 space-y-3">
              <h4 className="text-xs text-gray-400 uppercase tracking-wider font-semibold">Role Configuration</h4>
              <div className="grid grid-cols-2 gap-3">
                {VALID_ROLES.map((role) => (
                  <div key={role} className="flex items-center justify-between bg-wow-accent/40 rounded-lg px-3 py-2">
                    <span className="text-sm">{ROLE_LABELS[role]}</span>
                    <div className="flex items-center gap-1">
                      <button
                        type="button"
                        onClick={() => updateRoleSlot(role, roleSlots[role] - 1)}
                        className="w-6 h-6 rounded bg-gray-700 hover:bg-gray-600 text-gray-300 flex items-center justify-center text-xs transition-colors"
                      >
                        -
                      </button>
                      <span className="w-6 text-center text-sm font-mono">{roleSlots[role]}</span>
                      <button
                        type="button"
                        onClick={() => updateRoleSlot(role, roleSlots[role] + 1)}
                        className="w-6 h-6 rounded bg-gray-700 hover:bg-gray-600 text-gray-300 flex items-center justify-center text-xs transition-colors"
                      >
                        +
                      </button>
                    </div>
                  </div>
                ))}
              </div>
              <div className="flex items-center justify-between text-sm pt-1">
                <span className="text-gray-400">Total Slots:</span>
                <span className={`font-medium ${totalSlots < 2 ? 'text-red-400' : 'text-green-400'}`}>
                  {totalSlots}
                </span>
              </div>
              {totalSlots < 2 && (
                <p className="text-xs text-red-400">Multi-booster orders require at least 2 slots</p>
              )}
            </div>
          )}
        </div>

        {/* Payout Calculator */}
        {goldNum > 0 && (
          <div className="bg-midnight-deep rounded-lg p-4 space-y-2">
            <h4 className="text-xs text-gray-400 uppercase tracking-wider font-semibold">Payout Preview</h4>
            <div className="flex justify-between text-sm">
              <span className="text-gray-400">Total Gold</span>
              <span className="text-wow-gold font-medium">{formatGold(goldNum)}</span>
            </div>
            <div className="flex justify-between text-sm">
              <span className="text-gray-400">Boosters</span>
              <span className="text-white">{requiredBoosters}</span>
            </div>
            <div className="flex justify-between text-sm border-t border-gray-700 pt-2">
              <span className="text-gray-400">Per Booster ({Math.round(earningsRate * 100)}%)</span>
              <span className="text-green-400 font-medium">{formatGold(payoutPerBooster)}</span>
            </div>
            <div className="flex justify-between text-sm">
              <span className="text-gray-400">Platform Cut</span>
              <span className="text-purple-400 font-medium">
                {formatGold((goldNum - payoutPerBooster * requiredBoosters))}
              </span>
            </div>
          </div>
        )}

        {/* Notes */}
        <div>
          <label className="block text-xs text-gray-400 mb-1 uppercase tracking-wider font-semibold">Notes</label>
          <textarea
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            className="input w-full h-20 resize-none"
            placeholder="Optional notes about this order..."
          />
        </div>
      </form>
    </SlidePanel>
  )
}
