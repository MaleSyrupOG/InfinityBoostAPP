import { Plus } from 'lucide-react'
import type { RaidPriceData, RaidPriceKind } from '../../../services/api'
import { REGIONS, REGION_LABELS, getRegionPrice } from '../../../types/region'

/** A row of the form. Its key stays while it is written, and what is in the boxes is text until it is saved. */
export interface PriceRow {
  key: string
  id?: string
  kind: RaidPriceKind
  name: string
  description: string
  prices: Record<string, string>
  is_active: boolean
}

const WORDS: Record<RaidPriceKind, { title: string; one: string; note: string; example: string }> = {
  seat: { title: 'Types of seat', one: 'type of seat', note: 'What a customer buys to go. The catalog shows the cheapest one of each region.', example: 'e.g. VIP' },
  item: { title: 'Items', one: 'item', note: 'What a customer can pay for on top of their seat. One customer of each run gets it.', example: 'e.g. Trinket of the last boss' },
}

export const rowsOf = (list: RaidPriceData[]): PriceRow[] => list.map((price) => ({
  key: price.id ?? crypto.randomUUID(), id: price.id, kind: price.kind, name: price.name, description: price.description,
  prices: Object.fromEntries(REGIONS.map((region) => [region, String(getRegionPrice(price, region) || '')])), is_active: price.is_active,
}))

export const rowsToSave = (rows: PriceRow[]): RaidPriceData[] => rows.map(({ id, kind, name, description, prices, is_active }) => ({
  ...(id ? { id } : {}), kind, name: name.trim(), description: description.trim(), is_active,
  price_eu: Number(prices.eu || 0), price_us: Number(prices.us || 0), price_kr: Number(prices.kr || 0), price_tw: Number(prices.tw || 0),
}))

/** Nobody could buy a seat of a raid without one. */
export const sellsASeat = (rows: PriceRow[]): boolean =>
  rows.some((row) => row.kind === 'seat' && row.is_active && REGIONS.some((region) => Number(row.prices[region]) > 0))

interface RaidPriceFieldsProps {
  rows: PriceRow[]
  onChange: (rows: PriceRow[]) => void
}

/** The price list of a raid. What was sold is turned off and not removed: the API says it. */
export default function RaidPriceFields({ rows, onChange }: RaidPriceFieldsProps) {
  const change = (key: string, changes: Partial<PriceRow>) => onChange(rows.map((row) => (row.key === key ? { ...row, ...changes } : row)))
  const add = (kind: RaidPriceKind) =>
    onChange([...rows, { key: crypto.randomUUID(), kind, name: '', description: '', prices: {}, is_active: true }])

  return (
    <div className="space-y-4">
      {(['seat', 'item'] as const).map((kind) => {
        const words = WORDS[kind]
        return (
          <section key={kind} aria-label={words.title} className="border border-gray-700 rounded-lg p-3 space-y-3">
            <div>
              <h3 className="font-semibold">{words.title}</h3>
              <p className="text-xs text-gray-400">{words.note} Leave a price empty where it is not sold.</p>
            </div>
            {rows.filter((row) => row.kind === kind).map((row, index) => {
              const called = row.name.trim() || `New ${words.one} ${index + 1}`
              return (
                <fieldset key={row.key} aria-label={called} className={`bg-wow-accent/40 rounded-lg p-3 space-y-2 min-w-0 ${row.is_active ? '' : 'opacity-60'}`}>
                  <input
                    aria-label="Name" className="input" value={row.name} onChange={(e) => change(row.key, { name: e.target.value })}
                    maxLength={100} placeholder={words.example} required
                  />
                  <textarea
                    aria-label="What the customer gets" className="input" rows={2} value={row.description} maxLength={500}
                    onChange={(e) => change(row.key, { description: e.target.value })} placeholder="What the customer gets"
                  />
                  <div className="grid grid-cols-2 gap-2">
                    {REGIONS.map((region) => (
                      <label key={region} className="flex items-center gap-2 text-sm">
                        <span className="w-6 text-gray-400 shrink-0">{REGION_LABELS[region]}</span>
                        <input
                          type="number" min={0} max={999_999_999} step={1} className="input px-2 min-w-0" placeholder="Not sold"
                          value={row.prices[region] ?? ''} onChange={(e) => change(row.key, { prices: { ...row.prices, [region]: e.target.value } })}
                        />
                      </label>
                    ))}
                  </div>
                  <div className="flex items-center justify-between text-sm">
                    <label className="flex items-center gap-2 min-h-[44px]">
                      <input type="checkbox" checked={row.is_active} onChange={(e) => change(row.key, { is_active: e.target.checked })} />
                      On
                    </label>
                    <button
                      type="button" aria-label={`Remove ${called}`} className="text-red-400 hover:underline min-h-[44px]"
                      onClick={() => onChange(rows.filter((other) => other.key !== row.key))}
                    >
                      Remove
                    </button>
                  </div>
                </fieldset>
              )
            })}
            <button type="button" onClick={() => add(kind)} className="text-sm text-wow-gold hover:underline min-h-[44px] inline-flex items-center gap-1.5">
              <Plus size={14} aria-hidden="true" /> Add {kind === 'seat' ? 'a type of seat' : 'an item'}
            </button>
          </section>
        )
      })}
    </div>
  )
}
