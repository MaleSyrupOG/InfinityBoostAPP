import { useState } from 'react'
import { formatGold } from '../../../utils/format'
import { Service, BundleItem } from '../../../services/api'

/** What the form sends of a service. */
export interface IncludedService {
  service_id: string
  quantity: number
  preset_options: Record<string, unknown> | null
}

interface Row extends Omit<IncludedService, 'quantity'> {
  name: string
  quantity: string  // as it is being typed
  isIncluded: boolean
}

interface BundleServicesProps {
  /** What the bundle has when the form opens. */
  items: BundleItem[]
  allServices: Service[]
  gameId: string
}

const FIELD = 'service_items'

export function readIncludedServices(form: FormData): IncludedService[] {
  return form.getAll(FIELD).map((item) => JSON.parse(item as string))
}

const optionsText = (options: Record<string, unknown>) =>
  Object.entries(options).map(([name, value]) => `${name}: ${typeof value === 'boolean' ? (value ? 'Yes' : 'No') : value}`).join(' · ')

const gameName = (service?: Service) =>
  service?.game ? `${service.game.name}${service.game.subtitle ? ` - ${service.game.subtitle}` : ''}` : 'Unassigned'

/** The services of a bundle: how many of each and the options that they come with. What is sent replaces what the bundle
 *  has, so everything in it is shown, also what is inactive or of another game. */
export default function BundleServices({ items, allServices, gameId }: BundleServicesProps) {
  const [rows, setRows] = useState<Row[]>(() => items.map((item) => ({
    service_id: item.service_id, name: item.service_name, quantity: String(item.quantity), preset_options: item.preset_options,
    isIncluded: true,
  })))
  const change = (row: Row, changes: Partial<Row>) =>
    setRows((before) => before.map((other) => (other === row ? { ...other, ...changes } : other)))

  // Not a raid: it is only sold in its runs
  const offered = allServices.filter((service) => service.is_active && !service.raid_max_players && (!gameId || service.game_id === gameId))
  const groups = new Map<string, string[]>()
  // What was taken off stays in the list, to put it back as it was.
  for (const id of new Set([...offered.map((service) => service.id), ...rows.map((row) => row.service_id)])) {
    const game = gameName(allServices.find((service) => service.id === id))
    groups.set(game, [...(groups.get(game) ?? []), id])
  }

  const renderRow = (id: string, service: Service | undefined, name: string, row?: Row, index = 0) => (
    <div key={`${id}-${index}`} className="flex flex-wrap items-center gap-2 py-1 hover:bg-wow-card/50 px-2 rounded">
      <label className="flex flex-1 flex-wrap items-center gap-2 cursor-pointer">
        <input
          type="checkbox"
          checked={!!row?.isIncluded}
          onChange={(e) => {
            if (row) change(row, { isIncluded: e.target.checked })
            else setRows((before) => [...before, { service_id: id, name, quantity: '1', preset_options: null, isIncluded: true }])
          }}
          className="rounded"
        />
        <span>{name}</span>
        {service && (
          <span className="text-wow-gold text-sm">
            {[
              service.price_eu > 0 && `EU: ${formatGold(service.price_eu)}`,
              service.price_us > 0 && `US: ${formatGold(service.price_us)}`,
              service.price_kr > 0 && `KR: ${formatGold(service.price_kr)}`,
              service.price_tw > 0 && `TW: ${formatGold(service.price_tw)}`,
            ].filter(Boolean).join(' | ')}
          </span>
        )}
        {service && !service.is_active && <span className="text-xs text-red-400">Inactive</span>}
        {row?.preset_options && Object.keys(row.preset_options).length > 0 && (
          <span className="text-xs text-gray-400">{optionsText(row.preset_options)}</span>
        )}
      </label>
      {row?.isIncluded && (
        <input
          type="number"
          aria-label={`Quantity of ${name}`}
          value={row.quantity}
          onChange={(e) => change(row, { quantity: e.target.value })}
          min={1}
          required
          className="input w-20 py-1 text-sm"
        />
      )}
    </div>
  )

  return (
    <div className="bg-wow-accent rounded p-3 max-h-64 overflow-y-auto">
      {rows.filter((row) => row.isIncluded).map(({ service_id, quantity, preset_options }, index) => (
        <input key={index} type="hidden" name={FIELD} value={JSON.stringify({ service_id, quantity: Number(quantity), preset_options })} />
      ))}
      {offered.length === 0 && (
        <p className="text-gray-400 text-sm">No services available{gameId ? ' for this game' : ''}</p>
      )}
      {[...groups].map(([game, ids]) => (
        <div key={game} className="mb-2">
          {groups.size > 1 && (
            <div className="text-xs font-semibold text-purple-400 uppercase tracking-wider px-2 py-1 border-b border-gray-700 mb-1">
              {game}
            </div>
          )}
          {ids.map((id) => {
            const service = allServices.find((other) => other.id === id)
            const itsRows = rows.filter((row) => row.service_id === id)
            const name = service?.name ?? itsRows[0].name
            return itsRows.length > 0
              ? itsRows.map((row, index) => renderRow(id, service, name, row, index))
              : renderRow(id, service, name)
          })}
        </div>
      ))}
    </div>
  )
}
