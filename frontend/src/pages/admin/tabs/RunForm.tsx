import { useState, type FormEvent } from 'react'
import { useMutation } from '@tanstack/react-query'
import { raidsApi, type AdminRun, type RaidPrice, type RunData, type RunFormData } from '../../../services/api'
import { RolePlaces } from '../../../components/admin/TeamFields'
import Field from '../../../components/ui/Field'
import ClassAndSpec from '../../../components/raids/ClassAndSpec'
import { NOT_WHO_CONFIRMED_A_SEAT } from '../../../components/raids/LeaderForm'
import { REGIONS, REGION_LABELS, getRegionPrice, type Region } from '../../../types/region'
import { formatGold, formatMoment } from '../../../utils/format'
import { useAuth } from '../../../context/AuthContext'
import { paysThemselves } from '../../../utils/permissions'
import { nameOfKey } from '../../../utils/wow-constants'
import { apiReason } from '../../../utils/apiError'
import { onlyFaction } from '../../../utils/status'
import { fieldTime, hoursBefore, readFieldTime, timeBefore } from './fieldTime'

const ARMORS = ['plate', 'mail', 'leather', 'cloth']

/** Something that the run can sell: a line of the list of the raid, or one of the run that the list does not have any more. */
interface Line {
  key: string
  source: { id: string } | { raid_price_id: string }
  kind: 'seat' | 'item'
  name: string
  listed: number  // its price in the list, in the region of the run. 0: it has none there
  offered: string  // what the form proposes. A price that is not this one was written by the admin
  taken: number
  isSold: boolean
  price: string
  max: string
}

function linesOf(prices: RaidPrice[], region: Region, run?: AdminRun): Line[] {
  const sold = new Map((run?.sells ?? []).map((line) => [line.raid_price_id ?? line.id, line]))
  const isItsRegion = run?.region === region  // its prices are of that one: in another one they are the ones of the list
  const listed: Line[] = prices.filter((price) => price.is_active || sold.has(price.id)).map((price) => {
    const line = sold.get(price.id)
    const now = getRegionPrice(price, region)
    const offered = String((isItsRegion && line?.price) || now || '')
    return {
      key: price.id, source: { raid_price_id: price.id }, kind: price.kind, name: line?.name ?? price.name, listed: now,
      taken: line?.taken ?? 0, isSold: !!line, offered, price: offered, max: String((price.kind === 'seat' && line?.max_sold) || ''),
    }
  })
  const gone: Line[] = (run?.sells ?? []).filter((line) => !prices.some((price) => price.id === line.raid_price_id)).map((line) => {
    const offered = isItsRegion ? String(line.price) : ''
    return {
      key: line.id, source: { id: line.id }, kind: line.kind, name: line.name, listed: 0, taken: line.taken, isSold: true,
      offered, price: offered, max: String((line.kind === 'seat' && line.max_sold) || ''),
    }
  })
  return [...listed, ...gone]
}

const percent = (bp: number) => String(bp / 100)
const basisPoints = (written: string) => Math.round(Number(written) * 100)
const USUAL_EXTRA_BP = 500  // as LEADER_EXTRA_BP of the API

interface RunFormProps {
  offers: RunFormData
  /** The run that is edited, or the one that a new run is a copy of. */
  run?: AdminRun
  isCopy?: boolean
  onSaved: (run: AdminRun, isNew: boolean) => void
  onCancel: () => void
}

/** The form of a run. What cannot change any more is off and says why; the API refuses it too. */
export default function RunForm({ offers, run, isCopy = false, onSaved, onCancel }: RunFormProps) {
  const edited = isCopy ? undefined : run
  const { user } = useAuth()
  const [refusal, setRefusal] = useState<string | null>(null)
  const pricesOf = (raid: string) => offers.raids.find((one) => one.id === raid)?.raid_prices ?? []

  const [raidId, setRaidId] = useState(run?.service.id ?? (offers.raids.length === 1 ? offers.raids[0].id : ''))
  const [region, setRegion] = useState<Region>(run?.region ?? 'eu')
  const [start, setStart] = useState(edited ? fieldTime(edited.start_at) : '')
  const [cancelHours, setCancelHours] = useState(run ? hoursBefore(run.start_at, run.cancel_until) : '24')
  const [salesHours, setSalesHours] = useState(run ? hoursBefore(run.start_at, run.sales_close_at) : '2')
  const [seats, setSeats] = useState(String(run?.seats ?? ''))
  const [boosters, setBoosters] = useState(String(run?.boosters ?? ''))
  const [roles, setRoles] = useState(run?.roles ?? null)
  const [armor, setArmor] = useState(run?.armor ?? '')
  const [faction, setFaction] = useState(run?.faction ?? 'both')
  const [leader, setLeader] = useState(run?.leader ? { ...run.leader } : { user_id: '', character_class: '', spec: '' })
  const [keepsLeader, setKeepsLeader] = useState(false)
  const [extra, setExtra] = useState(percent(run?.leader_extra_bp ?? USUAL_EXTRA_BP))
  const [rate, setRate] = useState(percent(run?.boosters_rate_bp ?? offers.boosters_rate_bp))
  // A copy is a new run: it cannot sell what is off in the list now, or is not there
  const linesFor = (ofRaid: string, inRegion: Region) => {
    const all = linesOf(pricesOf(ofRaid), inRegion, ofRaid === run?.service.id ? run : undefined)
    return isCopy ? all.filter((line) => pricesOf(ofRaid).some((price) => price.id === line.key && price.is_active)) : all
  }
  const [lines, setLines] = useState<Line[]>(() => linesFor(raidId, region))
  const leftOut = isCopy ? (run?.sells ?? []).filter((sold) => !lines.some((line) => line.key === sold.raid_price_id)).map((sold) => sold.name) : []

  const raid = offers.raids.find((one) => one.id === raidId)
  const people = (Number(seats) || 0) + (Number(boosters) || 0)
  const fits = !raid || people <= raid.raid_max_players
  const formerLeader = edited?.leader && edited.leader.user_id !== leader.user_id ? edited.leader : null
  // Whoever leads it, before this form or after it, or boosts in it, leaves what it pays as it is: as it was saved, or as in every run
  const leads = paysThemselves(user, leader.user_id) || !!edited?.leader && paysThemselves(user, edited.leader.user_id)
  const another = leads ? 'You lead this run: another admin, or the owner, writes what its leader and its boosters get.' : edited?.cannot_write_pay
  const pays = another ? { leader_extra_bp: edited?.leader_extra_bp ?? USUAL_EXTRA_BP, boosters_rate_bp: edited?.boosters_rate_bp ?? offers.boosters_rate_bp }
    : { leader_extra_bp: basisPoints(extra), boosters_rate_bp: basisPoints(rate) }
  // Nor do they choose themselves, if what it pays is not the usual
  const canLead = offers.boosters.filter((one) => !(edited?.cannot_lead && one.id === user?.id))
  const isBought = !!edited?.bought, isRead = !!edited?.signed_up, isReserved = !!edited?.seats_taken
  const zone = Intl.DateTimeFormat().resolvedOptions().timeZone

  /** Another raid sells other things. In another region the same ones have another price, and what was chosen stays chosen. */
  const place = (nextRaid: string, nextRegion: Region) => {
    setRaidId(nextRaid)
    setRegion(nextRegion)
    setLines((before) => linesFor(nextRaid, nextRegion).map((line) => {
      const was = nextRaid === raidId ? before.find((one) => one.key === line.key) : undefined
      return was ? { ...line, isSold: was.isSold, max: was.max, price: was.price && was.price !== was.offered ? was.price : line.price } : line
    }))
  }
  const change = (key: string, changes: Partial<Line>) => setLines((before) => before.map((line) => (line.key === key ? { ...line, ...changes } : line)))

  // The browser takes a year of six digits while somebody writes it, and that is no date
  const startsAt = Number.isNaN(Date.parse(start)) ? null : readFieldTime(start, edited?.start_at)
  /** A limit that nobody touched goes back as it was: the hours of the form do not say it to the second. */
  const limit = (hours: string, saved?: string) => {
    if (edited && saved && startsAt === edited.start_at && hours === hoursBefore(edited.start_at, saved)) return saved
    return startsAt ? timeBefore(startsAt, hours) : null
  }
  const cancelUntil = limit(cancelHours, edited?.cancel_until), salesCloseAt = limit(salesHours, edited?.sales_close_at)
  const most = lines.filter((line) => line.isSold && line.kind === 'seat')
  const sellable = most.every((line) => line.max) ? most.reduce((sum, line) => sum + Number(line.max), 0) : Infinity

  const save = useMutation({
    mutationFn: (data: RunData) => (edited ? raidsApi.edit(edited, data) : raidsApi.schedule(data)),
    onSuccess: ({ data }) => onSaved(data, !edited),
    onError: (error: unknown) => setRefusal(apiReason(error, 'The run could not be saved. Try again.')),
  })

  const submit = (event: FormEvent) => {
    event.preventDefault()
    setRefusal(null)
    if (!startsAt || !cancelUntil || !salesCloseAt) {
      setRefusal('One of its dates is not right. Write it again')
      return
    }
    if (!lines.some((line) => line.isSold && line.kind === 'seat')) {
      setRefusal('Choose one type of seat at least')
      return
    }
    save.mutate({
      service_id: raidId, region, start_at: startsAt, cancel_until: cancelUntil, sales_close_at: salesCloseAt, seats: Number(seats),
      boosters: Number(boosters), roles, armor: armor || null, faction, ...pays,
      leader: leader.user_id ? { user_id: leader.user_id, character_class: leader.character_class, spec: leader.spec } : null,
      sells: lines.filter((line) => line.isSold).map((line) => ({
        ...line.source, price: Number(line.price), max_sold: line.kind === 'seat' && line.max ? Number(line.max) : null,
      })),
      ...(formerLeader ? { keep_leader: keepsLeader } : {}),
    })
  }

  if (offers.raids.length === 0 && !run) {
    return (
      <p className="text-gray-400">
        There is no raid to schedule. In Services, set how a service is sold to &ldquo;By the seat, in raid runs&rdquo; and write its price list.
      </p>
    )
  }

  return (
    <form onSubmit={submit} className="space-y-5">
      {isBought && <p className="text-sm text-yellow-400">Somebody has bought a seat: the raid, the region and the armor cannot change.</p>}
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <Field label="Raid" required>
          {(control) => (
            <select {...control} className="select" value={raidId} onChange={(e) => place(e.target.value, region)} disabled={isBought} required>
              <option value="">Choose a raid</option>
              {/* One that was turned off since keeps its runs */}
              {run && !raid && raidId === run.service.id && <option value={run.service.id}>{run.service.name} (off)</option>}
              {offers.raids.map((one) => <option key={one.id} value={one.id}>{one.name}</option>)}
            </select>
          )}
        </Field>
        <Field label="Region" required>
          {(control) => (
            <select {...control} className="select" value={region} onChange={(e) => place(raidId, e.target.value as Region)} disabled={isBought}>
              {REGIONS.map((one) => <option key={one} value={one}>{REGION_LABELS[one]}</option>)}
            </select>
          )}
        </Field>
      </div>

      <Field
        label="Starts" required
        hint={isReserved ? 'Somebody has a seat: only Move run changes the date.' : `On your clock (${zone}). Everybody else reads it on theirs.`}
      >
        {(control) => <input {...control} type="datetime-local" className="input" value={start} onChange={(e) => setStart(e.target.value)} disabled={isReserved} required />}
      </Field>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <Field
          label="Refund Until (Hours Before the Start)" required
          hint={edited?.cannot_cancel ? 'You have a seat in it: another admin, or the owner, changes this.' : cancelUntil && formatMoment(cancelUntil)}
        >
          {(control) => <input {...control} type="number" className="input" min={0} step="any" value={cancelHours} onChange={(e) => setCancelHours(e.target.value)} disabled={!!edited?.cannot_cancel} required />}
        </Field>
        <Field label="Sales Close (Hours Before the Start)" required hint={salesCloseAt && formatMoment(salesCloseAt)}>
          {(control) => <input {...control} type="number" className="input" min={0} step="any" value={salesHours} onChange={(e) => setSalesHours(e.target.value)} required />}
        </Field>
      </div>

      <div className="grid grid-cols-2 gap-3">
        <Field label="Seats" required hint={edited && edited.seats_taken > 0 && `${edited.seats_taken} taken`}>
          {(control) => <input {...control} type="number" className="input" min={Math.max(1, edited?.seats_taken ?? 0)} max={40} value={seats} onChange={(e) => setSeats(e.target.value)} required />}
        </Field>
        <Field label="Boosters" required hint={edited && edited.spots_taken > 0 ? `${edited.spots_taken} in, the leader included` : 'The leader included'}>
          {(control) => <input {...control} type="number" className="input" min={Math.max(2, edited?.spots_taken ?? 0)} max={40} value={boosters} onChange={(e) => setBoosters(e.target.value)} required />}
        </Field>
      </div>
      {raid && people > 0 && (
        <p role="status" className={`text-sm ${fits ? 'text-gray-400' : 'text-red-400'}`}>
          {people} of the {raid.raid_max_players} players that fit in {raid.name}
        </p>
      )}
      {Number(boosters) > 1 && <RolePlaces value={{ boosters: Number(boosters), roles }} onChange={(team) => setRoles(team.roles)} />}

      <Field label="Armor" optional hint="Of a run where most boosters wear one: all of it that drops is for the customers, and only the classes that wear it can buy a seat.">
        {(control) => (
          <select {...control} className="select" value={armor} onChange={(e) => setArmor(e.target.value)} disabled={isBought}>
            <option value="">Any</option>
            {ARMORS.map((one) => <option key={one} value={one}>{nameOfKey(one)}</option>)}
          </select>
        )}
      </Field>
      <Field label="Faction" required hint="In a run of only one, nobody of the other buys a seat, signs up or leads it.">
        {(control) => (
          <select {...control} className="select" value={faction} onChange={(e) => setFaction(e.target.value)}>
            <option value="both">Alliance and Horde</option>
            {['alliance', 'horde'].map((one) => <option key={one} value={one}>{onlyFaction({ faction: one })}</option>)}
          </select>
        )}
      </Field>

      <fieldset className="border border-gray-700 rounded-lg p-3 space-y-3 min-w-0">
        <legend className="px-1 font-semibold">What it sells</legend>
        <p className="text-xs text-gray-500">The names and the texts are copied from the price list of the raid. A change there is for the next runs.</p>
        {leftOut.length > 0 && <p className="text-sm text-yellow-400">Not in the price list now, so not copied: {leftOut.join(', ')}.</p>}
        {lines.length === 0 && <p className="text-sm text-gray-400">{raidId ? 'The price list of this raid is empty.' : 'Choose a raid first.'}</p>}
        {(['seat', 'item'] as const).map((kind) => lines.filter((line) => line.kind === kind).map((line) => (
          <div key={line.key} role="group" aria-label={line.name} className="bg-wow-accent/40 rounded-lg p-3 space-y-2">
            <label className="flex items-center gap-2 min-h-[32px]">
              <input type="checkbox" checked={line.isSold} onChange={(e) => change(line.key, { isSold: e.target.checked })} />
              <span className="min-w-0 break-words">{line.name}</span>
              {kind === 'item' && <span className="text-xs text-gray-400 shrink-0">Item, for one customer</span>}
              {line.taken > 0 && <span className="text-xs text-gray-400 shrink-0">{line.taken} taken</span>}
            </label>
            {line.isSold && (
              <div className="grid grid-cols-2 gap-2">
                <label className="text-xs text-gray-400">
                  Price
                  <input type="number" className="input" min={1} max={999_999_999} step={1} value={line.price} onChange={(e) => change(line.key, { price: e.target.value })} required />
                  {(!line.listed || line.listed !== Number(line.price)) && (
                    <span className="block mt-1">{line.listed ? `In the list: ${formatGold(line.listed)}` : `The list has no price for ${REGION_LABELS[region]}`}</span>
                  )}
                </label>
                {kind === 'seat' && (
                  <label className="text-xs text-gray-400">
                    Maximum
                    <input type="number" className="input" min={Math.max(1, line.taken)} max={Number(seats) || 40} step={1} placeholder="All the seats" value={line.max} onChange={(e) => change(line.key, { max: e.target.value })} />
                  </label>
                )}
              </div>
            )}
          </div>
        )))}
        {sellable < Number(seats) && <p className="text-sm text-yellow-400">With these maximums, {sellable} of the {seats} seats can be sold.</p>}
      </fieldset>

      <fieldset className="border border-gray-700 rounded-lg p-3 space-y-3 min-w-0">
        <legend className="px-1 font-semibold">Leader</legend>
        <Field
          label="Who leads it" optional
          hint={['They have one of the places of the boosters. You can choose them later.', isBought && NOT_WHO_CONFIRMED_A_SEAT,
            canLead.length < offers.boosters.length && `${edited?.cannot_lead}.`].filter(Boolean).join(' ')}
        >
          {(control) => (
            <select {...control} className="select" value={leader.user_id} onChange={(e) => setLeader({ ...leader, user_id: e.target.value })}>
              <option value="">Nobody yet</option>
              {run?.leader && !offers.boosters.some((one) => one.id === run.leader!.user_id) && <option value={run.leader.user_id}>{run.leader.name}</option>}
              {canLead.map((one) => <option key={one.id} value={one.id}>{one.name}</option>)}
            </select>
          )}
        </Field>
        {leader.user_id && <ClassAndSpec value={leader} onChange={(plays) => setLeader({ ...leader, ...plays })} />}
        {formerLeader && (
          <label className="flex items-center gap-2 min-h-[44px] text-sm">
            <input type="checkbox" checked={keepsLeader} onChange={(e) => setKeepsLeader(e.target.checked)} />
            <span className="min-w-0 break-words">{formerLeader.name} stays as a booster, if a spot is free</span>
          </label>
        )}
      </fieldset>

      {isRead && <p className="text-sm text-yellow-400">A booster has signed up and read what it pays: these two cannot change.</p>}
      {another && !isRead && <p className="text-sm text-gray-400">{another}</p>}
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <Field label="Leader's extra (%)" required hint="Of the part of the boosters.">
          {(control) => <input {...control} type="number" className="input" min={0} max={100} step="0.01" value={another ? percent(pays.leader_extra_bp) : extra} onChange={(e) => setExtra(e.target.value)} disabled={isRead || !!another} required />}
        </Field>
        <Field label="Part of the boosters (%)" required hint="Of what the customers pay. They share it equally.">
          {(control) => <input {...control} type="number" className="input" min={0} max={100} step="0.01" value={another ? percent(pays.boosters_rate_bp) : rate} onChange={(e) => setRate(e.target.value)} disabled={isRead || !!another} required />}
        </Field>
      </div>

      {refusal && <p role="alert" className="text-sm text-red-400">{refusal}</p>}
      <div className="flex gap-3 pt-2">
        <button type="button" onClick={onCancel} className="btn-secondary flex-1">Cancel</button>
        <button type="submit" className="btn-primary flex-1" disabled={save.isPending || !fits}>
          {save.isPending ? 'Saving...' : edited ? 'Save changes' : 'Schedule run'}
        </button>
      </div>
    </form>
  )
}
