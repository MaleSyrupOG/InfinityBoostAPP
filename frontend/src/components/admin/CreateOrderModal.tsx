import { formatGold, formatPercent } from '../../utils/format'
import { useState, useMemo } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { adminApi, categoryName, servicesApi } from '../../services/api'
import type { Service, AdminCreateOrderData } from '../../services/api'
import { DetailRow, SlidePanel, useToast } from './shared'
import { FACTIONS, regionOptions, StillToChoose } from '../Choice'
import Field from '../ui/Field'
import { useBoosterEarningsRate, calculatePayout } from '../../hooks/useConfig'
import { useOrderId } from '../../hooks/useOrderId'
import TeamFields, { missingOfTeam } from './TeamFields'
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

  const missing = [
    !customerDiscordId.trim() && 'Customer Discord ID', !serviceId && 'Service', goldNum < 1 && 'Total', !characterName.trim() && 'Name', !characterRealm.trim() && 'Realm',
    !faction && 'Faction', !region && 'Region', missingOfTeam(team),
  ]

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
        <div className="space-y-3">
          <StillToChoose names={missing} />
          <div className="flex gap-2">
            <button type="button" onClick={() => { resetForm(); onClose() }} className="btn-secondary text-sm flex-1">Cancel</button>
            <button type="submit" form="create-order-form" disabled={!isValid || createMutation.isPending} className="btn-primary text-sm flex-1">
              {createMutation.isPending ? 'Creating...' : 'Create Order'}
            </button>
          </div>
        </div>
      }
    >
      <form id="create-order-form" onSubmit={handleSubmit} className="space-y-4">
        <Field
          label="Customer Discord ID" required
          error={isForThemselves ? ANOTHER_ADMIN_WRITES : customerDiscordId.trim() && !DISCORD_ID.test(customerDiscordId.trim()) ? 'A Discord ID has 17 to 20 digits' : undefined}
        >
          {(control) => (
            <input
              {...control} type="text" value={customerDiscordId} onChange={(e) => setCustomerDiscordId(e.target.value)} className="input w-full"
              placeholder="e.g., 123456789012345678" required
            />
          )}
        </Field>

        <Field label="Service" required>
          {(control) => (
            <select {...control} value={serviceId} onChange={(e) => chooseService(e.target.value)} className="select w-full" required>
              <option value="">Choose the service</option>
              {activeServices.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name} ({categoryName(s.category)})
                </option>
              ))}
            </select>
          )}
        </Field>

        <Field label="Total" required>
          {(control) => (
            <input {...control} type="number" value={totalGold} onChange={(e) => setTotalGold(e.target.value)} min={1} className="input w-full" placeholder="e.g., 100000" required />
          )}
        </Field>

        <section aria-labelledby="create-order-character">
          <h3 id="create-order-character" className="text-base font-bold mb-2">Character</h3>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Field label="Name" required>
              {(control) => (
                <input {...control} type="text" value={characterName} onChange={(e) => setCharacterName(e.target.value)} className="input w-full" placeholder="CharacterName" required />
              )}
            </Field>
            <Field label="Realm" required>
              {(control) => (
                <input {...control} type="text" value={characterRealm} onChange={(e) => setCharacterRealm(e.target.value)} className="input w-full" placeholder="Silvermoon" required />
              )}
            </Field>
            <Field label="Class" optional>
              {(control) => <ClassSelect {...control} className="select w-full" value={characterClass} onChange={setCharacterClass} />}
            </Field>
            <Field label="Faction" required>
              {(control) => (
                <select {...control} value={faction} onChange={(e) => setFaction(e.target.value as typeof faction)} className="select w-full" required>
                  <option value="">Choose the faction</option>
                  {FACTIONS.map(({ value, label }) => <option key={value} value={value}>{label}</option>)}
                </select>
              )}
            </Field>
            <Field label="Region" required>
              {(control) => (
                <select {...control} value={region} onChange={(e) => setRegion(e.target.value as typeof region)} className="select w-full" required>
                  <option value="">Choose the region</option>
                  {regionOptions().map(({ value, label }) => <option key={value} value={value}>{label}</option>)}
                </select>
              )}
            </Field>
          </div>
        </section>

        {/* The ones of the service until somebody changes them */}
        <TeamFields value={team} onChange={setTeam} />

        {goldNum > 0 && (
          <section aria-labelledby="create-order-payout" className="bg-midnight-deep rounded-lg p-4 space-y-2">
            <h3 id="create-order-payout" className="text-base font-bold">Payout Preview</h3>
            <DetailRow label="Total" value={formatGold(goldNum)} gold />
            <DetailRow label="Boosters" value={String(requiredBoosters)} />
            <DetailRow
              label={`Per Booster (${formatPercent(earningsRate * 100)}${requiredBoosters > 1 ? ` split between ${requiredBoosters}` : ''})`}
              value={formatGold(payoutPerBooster)} gold
            />
            <DetailRow label="Platform Earnings" value={formatGold(goldNum - payoutPerBooster * requiredBoosters)} gold />
          </section>
        )}

        <Field label="Notes" optional>
          {(control) => <textarea {...control} value={notes} onChange={(e) => setNotes(e.target.value)} className="input w-full h-20 resize-none" />}
        </Field>
      </form>
    </SlidePanel>
  )
}
