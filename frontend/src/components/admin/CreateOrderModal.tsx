import { formatGold, formatPercent } from '../../utils/format'
import { useState, useMemo } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { adminApi, categoryName, servicesApi } from '../../services/api'
import type { Service, AdminCreateOrderData } from '../../services/api'
import { SlidePanel, useToast } from './shared'
import { useBoosterEarningsRate, calculatePayout } from '../../hooks/useConfig'
import { useOrderId } from '../../hooks/useOrderId'
import TeamFields from './TeamFields'
import ClassSelect from '../ClassSelect'
import { useAuth } from '../../context/AuthContext'
import { ANOTHER_ADMIN_WRITES } from '../../utils/permissions'
import { SOLO, teamProblem, teamToSave } from '../../utils/team'
import { apiReason } from '../../utils/apiError'

const DISCORD_ID = /^\d{17,20}$/  // as the API checks it

interface CreateOrderModalProps {
  isOpen: boolean
  onClose: () => void
}

export default function CreateOrderModal({ isOpen, onClose }: CreateOrderModalProps) {
  const queryClient = useQueryClient()
  const { addToast } = useToast()
  const { user } = useAuth()
  const earningsRate = useBoosterEarningsRate()

  // Form state
  const [customerDiscordId, setCustomerDiscordId] = useState('')
  const [serviceId, setServiceId] = useState('')
  const [totalGold, setTotalGold] = useState('')
  const [characterName, setCharacterName] = useState('')
  const [characterRealm, setCharacterRealm] = useState('')
  const [characterClass, setCharacterClass] = useState('')
  // Nobody has said them yet: who receives the gold, and who can invite the customer in the game, depend on both
  const [faction, setFaction] = useState<AdminCreateOrderData['faction'] | ''>('')
  const [region, setRegion] = useState<AdminCreateOrderData['region'] | ''>('')
  const [notes, setNotes] = useState('')
  const [team, setTeam] = useState(SOLO)

  // Services query
  const { data: servicesData } = useQuery({
    queryKey: ['services-for-sale'],
    queryFn: () => servicesApi.list(),
    enabled: isOpen,
  })
  const services: Service[] = servicesData?.data ?? []
  // A raid is only sold in its runs, and the API refuses it here
  const activeServices = services.filter((s) => s.is_active && !s.raid_max_players)

  // Computed values
  const goldNum = parseInt(totalGold) || 0
  const requiredBoosters = team.boosters
  const payoutPerBooster = requiredBoosters > 0
    ? calculatePayout(goldNum, earningsRate, requiredBoosters)
    : 0

  // Validation
  const isForThemselves = !user?.is_owner && customerDiscordId.trim() === user?.discord_id  // it starts paid
  const isValid = useMemo(() => {
    if (!DISCORD_ID.test(customerDiscordId.trim()) || isForThemselves) return false
    if (!serviceId || !totalGold || goldNum < 1) return false
    if (!characterName.trim() || !characterRealm.trim() || !faction || !region) return false
    return !teamProblem(team)
  }, [customerDiscordId, isForThemselves, serviceId, totalGold, goldNum, characterName, characterRealm, faction, region, team])

  // Mutation
  const askFor = useOrderId(`admin/${customerDiscordId.trim()}/${serviceId}`)
  const createMutation = useMutation({
    mutationFn: (data: AdminCreateOrderData) => askFor(data, (order_id) => adminApi.createOrder({ ...data, order_id })),
    onSuccess: (resp) => {
      const orderNum = resp.data?.order_number ?? 'order'
      queryClient.invalidateQueries({ queryKey: ['admin-orders'] })
      queryClient.invalidateQueries({ queryKey: ['admin-stats'] })
      addToast({ type: 'success', title: `Order ${orderNum} created` })
      resetForm()
      onClose()
    },
    onError: (error: unknown) => {
      addToast({ type: 'error', title: 'Failed to create order', message: apiReason(error, (error as Error).message) })
    },
  })

  function resetForm() {
    setCustomerDiscordId('')
    setServiceId('')
    setTotalGold('')
    setCharacterName('')
    setCharacterRealm('')
    setCharacterClass('')
    setFaction('')
    setRegion('')
    setNotes('')
    setTeam(SOLO)
  }

  function chooseService(id: string) {
    setServiceId(id)
    const service = activeServices.find((s) => s.id === id)
    setTeam(service ? { boosters: service.default_boosters_required, roles: service.role_template } : SOLO)
  }

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault()
    if (!isValid || !faction || !region) return

    const { boosters, roles } = teamToSave(team)
    const payload: AdminCreateOrderData = {
      service_id: serviceId,
      customer_discord_id: customerDiscordId.trim(),
      total_gold: goldNum,
      character_name: characterName.trim(),
      character_realm: characterRealm.trim(),
      character_class: characterClass || null,
      faction,
      region,
      notes: notes.trim() || null,
      required_boosters: boosters,
      role_template_override: roles,
    }
    createMutation.mutate(payload)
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
          {customerDiscordId.trim() && !DISCORD_ID.test(customerDiscordId.trim()) && (
            <p className="text-xs text-red-400 mt-1">A Discord ID has 17 to 20 digits</p>
          )}
          {isForThemselves && <p className="text-xs text-red-400 mt-1">{ANOTHER_ADMIN_WRITES}</p>}
        </div>

        {/* Service Selection */}
        <div>
          <label className="block text-xs text-gray-400 mb-1 uppercase tracking-wider font-semibold">Service *</label>
          <select
            value={serviceId}
            onChange={(e) => chooseService(e.target.value)}
            className="select w-full"
            required
          >
            <option value="">Select a service...</option>
            {activeServices.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name} ({categoryName(s.category)})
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
              <label htmlFor="create-order-class" className="block text-xs text-gray-400 mb-1">Class</label>
              <ClassSelect id="create-order-class" className="select w-full" value={characterClass} onChange={setCharacterClass} />
            </div>
            <div>
              <label htmlFor="create-order-faction" className="block text-xs text-gray-400 mb-1">Faction *</label>
              <select
                id="create-order-faction"
                value={faction}
                onChange={(e) => setFaction(e.target.value as typeof faction)}
                className="select w-full"
                required
              >
                <option value="">Choose the faction</option>
                <option value="horde">Horde</option>
                <option value="alliance">Alliance</option>
              </select>
            </div>
          </div>
          <div className="mt-3">
            <label htmlFor="create-order-region" className="block text-xs text-gray-400 mb-1">Region *</label>
            <select
              id="create-order-region"
              value={region}
              onChange={(e) => setRegion(e.target.value as typeof region)}
              className="select w-full"
              required
            >
              <option value="">Choose the region</option>
              <option value="eu">EU</option>
              <option value="us">US</option>
              <option value="kr">KR</option>
              <option value="tw">TW</option>
            </select>
          </div>
        </div>

        {/* Boosters needed: the ones of the service until somebody changes them */}
        <TeamFields value={team} onChange={setTeam} />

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
              <span className="text-gray-400">
                Per Booster ({formatPercent(earningsRate * 100)}{requiredBoosters > 1 && ` split between ${requiredBoosters}`})
              </span>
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
