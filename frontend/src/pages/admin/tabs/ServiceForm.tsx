import { useEffect, useState, type ReactNode } from 'react'
import { categoryOptions, CreateServiceData, Game, Service } from '../../../services/api'
import { SlidePanel } from '../../../components/admin/shared'
import TeamFields from '../../../components/admin/TeamFields'
import Field from '../../../components/ui/Field'
import { REGIONS, REGION_LABELS, getRegionPrice } from '../../../types/region'
import { SOLO, teamProblem, teamToSave } from '../../../utils/team'
import RaidPriceFields, { rowsOf, rowsToSave, sellsASeat, type PriceRow } from './RaidPriceFields'
import type { Toast } from '../../../components/admin/shared'
import { ON_OR_OFF } from './CatalogButtons'
import { ImageField } from './CatalogImage'

interface ServiceFormProps {
  isOpen: boolean
  editingService: Service | null
  games: Game[]
  onClose: () => void
  /** Of one that is saved. */
  image: ReactNode
  createServiceMutation: {
    isPending: boolean
    mutate: (data: CreateServiceData) => void
  }
  updateServiceMutation: {
    isPending: boolean
    mutate: (args: { id: string; data: Partial<CreateServiceData> }) => void
  }
  addToast: (toast: Omit<Toast, 'id'>) => void
}

export default function ServiceForm({
  isOpen,
  editingService,
  games,
  onClose,
  image,
  createServiceMutation,
  updateServiceMutation,
  addToast,
}: ServiceFormProps) {
  const [team, setTeam] = useState(SOLO)
  const [isRaid, setIsRaid] = useState(false)
  const [priceRows, setPriceRows] = useState<PriceRow[]>([])
  useEffect(() => {
    if (!isOpen) return
    setIsRaid(!!editingService?.raid_max_players)
    setPriceRows(rowsOf(editingService?.raid_prices ?? []))
    setTeam(editingService
      ? { boosters: editingService.default_boosters_required, roles: editingService.role_template }
      : SOLO)
  }, [isOpen, editingService])

  return (
    <SlidePanel
      isOpen={isOpen}
      onClose={onClose}
      title={editingService ? 'Edit Service' : 'Create Service'}
      width="lg"
    >
      <form
        onSubmit={(e) => {
          e.preventDefault()
          const form = e.target as HTMLFormElement
          const formData = new FormData(form)
          const gameIdValue = formData.get('game_id') as string
          const priceEu = parseInt(formData.get('price_eu') as string) || 0
          const priceUs = parseInt(formData.get('price_us') as string) || 0
          const priceKr = parseInt(formData.get('price_kr') as string) || 0
          const priceTw = parseInt(formData.get('price_tw') as string) || 0
          if (isRaid && !sellsASeat(priceRows)) {
            addToast({ type: 'error', title: 'A raid needs one type of seat that is on, with a price in some region' })
            return
          }
          if (!isRaid && priceEu <= 0 && priceUs <= 0 && priceKr <= 0 && priceTw <= 0) {
            addToast({ type: 'error', title: 'At least one regional price must be greater than 0' })
            return
          }
          const estMinutesRaw = formData.get('estimated_minutes') as string
          const estMinutes = estMinutesRaw ? parseInt(estMinutesRaw) : null
          if (estMinutes !== null && estMinutes <= 0) {
            addToast({ type: 'error', title: 'Expected duration must be greater than 0' })
            return
          }
          const problem = isRaid ? null : teamProblem(team)
          if (problem) {
            addToast({ type: 'error', title: problem })
            return
          }
          // The boosters of a raid are the ones of each run
          const { boosters, roles } = isRaid ? SOLO : teamToSave(team)
          const serviceData = {
            name: formData.get('name') as string,
            category: formData.get('category') as string,
            description: formData.get('description') as string,
            plain_description: (formData.get('plain_description') as string) || null,
            price_eu: priceEu,
            price_us: priceUs,
            price_kr: priceKr,
            price_tw: priceTw,
            is_active: (formData.get('is_active') as string) === 'true',
            sort_order: parseInt(formData.get('sort_order') as string) || 0,
            estimated_minutes: estMinutes,
            default_boosters_required: boosters,
            role_template: roles,
            raid_max_players: isRaid ? parseInt(formData.get('raid_max_players') as string) : null,
            raid_prices: isRaid ? rowsToSave(priceRows) : [],
            game_id: gameIdValue && gameIdValue !== '' ? gameIdValue : null,
          }
          if (editingService) {
            updateServiceMutation.mutate({ id: editingService.id, data: serviceData })
          } else {
            createServiceMutation.mutate(serviceData)
          }
        }}
        className="space-y-4"
      >
        <Field label="Name" required>
          {(control) => <input {...control} type="text" name="name" className="input" defaultValue={editingService?.name} required />}
        </Field>
        <Field label="Category" required>
          {(control) => (
            <select {...control} name="category" className="select" defaultValue={editingService?.category} required>
              {categoryOptions(games.find((game) => game.id === editingService?.game_id)).map(opt => (
                <option key={opt.value} value={opt.value}>{opt.label}</option>
              ))}
            </select>
          )}
        </Field>
        <Field label="Game" optional hint="The game where the website shows it.">
          {(control) => (
            <select {...control} name="game_id" className="select" defaultValue={editingService?.game_id || ''}>
              <option value="">No game</option>
              {games.map(g => (
                <option key={g.id} value={g.id}>
                  {g.name}{g.subtitle ? ` - ${g.subtitle}` : ''}
                </option>
              ))}
            </select>
          )}
        </Field>
        <Field label="Description" required>
          {(control) => <textarea {...control} name="description" className="input" rows={3} defaultValue={editingService?.description} required />}
        </Field>
        <Field label="Description in Plain Words" optional hint="For customers who don't know the game's terms. The website shows this one first.">
          {(control) => <textarea {...control} name="plain_description" className="input" rows={2} defaultValue={editingService?.plain_description ?? ''} />}
        </Field>
        <ImageField>{image}</ImageField>
        <Field label="How It Is Sold" required hint={isRaid && 'Only in the runs that you schedule in Raid Runs. The other pages show the price of its cheapest seat and lead there.'}>
          {(control) => (
            <select {...control} className="select" value={isRaid ? 'raid' : 'service'} onChange={(e) => setIsRaid(e.target.value === 'raid')}>
              <option value="service">Ordered on its own</option>
              <option value="raid">By the seat, in raid runs</option>
            </select>
          )}
        </Field>
        {isRaid ? (
          <>
            <Field label="Players in the Raid" required hint="The seats and the boosters of a run cannot be more than this together. 40 at most.">
              {(control) => (
                <input {...control} type="number" name="raid_max_players" className="input" min={3} max={40} required defaultValue={editingService?.raid_max_players ?? 30} />
              )}
            </Field>
            <RaidPriceFields rows={priceRows} onChange={setPriceRows} />
          </>
        ) : (
          <div className="grid grid-cols-2 gap-3">
            {REGIONS.map((region) => (
              <Field key={region} label={`Price ${REGION_LABELS[region]} (gold)`}>
                {(control) => <input {...control} type="number" name={`price_${region}`} className="input" defaultValue={editingService ? getRegionPrice(editingService, region) : 0} />}
              </Field>
            ))}
            <p className="col-span-2 text-xs text-gray-400">At least one price is required. Leave 0 where it is not sold.</p>
          </div>
        )}
        <Field label="Expected Duration (minutes)" optional hint="How long it usually takes.">
          {(control) => <input {...control} type="number" name="estimated_minutes" className="input" min="1" defaultValue={editingService?.estimated_minutes ?? ''} placeholder="e.g., 60" />}
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Status" required>
            {(control) => (
              <select {...control} name="is_active" className="select" defaultValue={String(editingService?.is_active ?? true)}>
                {ON_OR_OFF.map(([value, name]) => <option key={value} value={value}>{name}</option>)}
              </select>
            )}
          </Field>
          <Field label="Sort Order" optional hint="The lowest goes first.">
            {(control) => <input {...control} type="number" name="sort_order" className="input" defaultValue={editingService?.sort_order ?? 0} />}
          </Field>
        </div>
        {!isRaid && <TeamFields value={team} onChange={setTeam} />}
        <div className="flex gap-3 pt-2">
          <button type="button" onClick={onClose} className="btn-secondary flex-1">
            Cancel
          </button>
          <button type="submit" className="btn-primary flex-1" disabled={createServiceMutation.isPending || updateServiceMutation.isPending}>
            {editingService
              ? (updateServiceMutation.isPending ? 'Saving...' : 'Save Changes')
              : (createServiceMutation.isPending ? 'Creating...' : 'Create Service')
            }
          </button>
        </div>
      </form>
    </SlidePanel>
  )
}
