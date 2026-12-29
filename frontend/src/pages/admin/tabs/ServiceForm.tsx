import { useEffect, useState } from 'react'
import { Service, CreateServiceData, Game, API_URL } from '../../../services/api'
import { SlidePanel } from '../../../components/admin/shared'
import TeamFields from '../../../components/admin/TeamFields'
import { SOLO, teamProblem, teamToSave } from '../../../utils/team'
import RaidPriceFields, { rowsOf, rowsToSave, sellsASeat, type PriceRow } from './RaidPriceFields'
import type { Toast } from '../../../components/admin/shared'

const DEFAULT_CATEGORIES = [
  { value: 'MYTHIC_PLUS', label: 'Mythic+' },
  { value: 'RAID', label: 'Raids' },
  { value: 'PVP', label: 'PvP' },
  { value: 'LEVELING', label: 'Leveling' },
  { value: 'ACHIEVEMENT', label: 'Achievements' },
]

function getCategoryOptions(games: Game[], gameId: string | null | undefined) {
  if (!gameId) return DEFAULT_CATEGORIES
  const game = games.find(g => g.id === gameId)
  if (game?.categories && game.categories.length > 0) {
    return game.categories.map(c => ({
      value: c,
      label: c.replace(/_/g, ' ').replace(/\b\w/g, l => l.toUpperCase()),
    }))
  }
  return DEFAULT_CATEGORIES
}

interface ServiceFormProps {
  isOpen: boolean
  editingService: Service | null
  games: Game[]
  onClose: () => void
  onImageUpload: (serviceId: string, file: File) => void
  onImageDelete: (serviceId: string) => void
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
  onImageUpload,
  onImageDelete,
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
      title={editingService ? 'Edit Service' : 'Create New Service'}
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
        {editingService && (
          <div>
            <label className="block text-sm mb-1">Service Image</label>
            {editingService.image_url ? (
              <div className="relative">
                <img
                  src={`${API_URL}${editingService.image_url}`}
                  alt={editingService.name}
                  className="w-full h-40 object-cover rounded"
                  onError={(e) => {
                    const img = e.currentTarget
                    img.style.display = 'none'
                    const fallback = img.nextElementSibling as HTMLElement | null
                    if (fallback) fallback.style.display = 'flex'
                  }}
                />
                <div
                  className="items-center justify-center w-full h-40 bg-wow-accent/50 rounded text-gray-400 flex-col"
                  style={{ display: 'none' }}
                >
                  <div className="text-lg">Image not found</div>
                  <div className="text-xs">Upload a new one below</div>
                </div>
                <div className="flex gap-2 mt-2">
                  <label className="btn-secondary text-sm cursor-pointer flex-1 text-center">
                    Replace Image
                    <input
                      type="file"
                      accept="image/*"
                      className="hidden"
                      onChange={(e) => {
                        const file = e.target.files?.[0]
                        if (file) onImageUpload(editingService.id, file)
                        e.target.value = ''
                      }}
                    />
                  </label>
                  <button
                    type="button"
                    onClick={() => onImageDelete(editingService.id)}
                    className="btn-secondary text-sm text-red-400 hover:text-red-300"
                  >
                    Remove
                  </button>
                </div>
              </div>
            ) : (
              <label className="flex items-center justify-center w-full h-40 border-2 border-dashed border-gray-600 rounded cursor-pointer hover:border-wow-gold transition-colors">
                <div className="text-center text-gray-400">
                  <div className="text-2xl mb-1">+</div>
                  <div className="text-xs">Upload Image</div>
                </div>
                <input
                  type="file"
                  accept="image/*"
                  className="hidden"
                  onChange={(e) => {
                    const file = e.target.files?.[0]
                    if (file) onImageUpload(editingService.id, file)
                    e.target.value = ''
                  }}
                />
              </label>
            )}
          </div>
        )}

        <div>
          <label className="block text-sm mb-1">Name</label>
          <input type="text" name="name" className="input" defaultValue={editingService?.name} required />
        </div>
        <div>
          <label className="block text-sm mb-1">Category</label>
          <select name="category" className="select" defaultValue={editingService?.category} required>
            {getCategoryOptions(games, editingService?.game_id).map(opt => (
              <option key={opt.value} value={opt.value}>{opt.label}</option>
            ))}
          </select>
        </div>
        <div>
          <label className="block text-sm mb-1">Game</label>
          <select name="game_id" className="select" defaultValue={editingService?.game_id || ''}>
            <option value="">No game assigned</option>
            {games.map(g => (
              <option key={g.id} value={g.id}>
                {g.name}{g.subtitle ? ` - ${g.subtitle}` : ''}
              </option>
            ))}
          </select>
          <p className="text-xs text-gray-500 mt-1">Assign this service to a game for frontend grouping</p>
        </div>
        <div>
          <label className="block text-sm mb-1">Description</label>
          <textarea name="description" className="input" rows={3} defaultValue={editingService?.description} required />
        </div>
        <div>
          <label className="block text-sm mb-1">Customer-facing description (avoid WoW jargon)</label>
          <textarea name="plain_description" className="input" rows={2} defaultValue={editingService?.plain_description ?? ''} placeholder="Plain-language description for customers unfamiliar with boosting terms" />
        </div>
        <div>
          <label htmlFor="service-sold" className="block text-sm mb-1">How it is sold</label>
          <select id="service-sold" className="select" value={isRaid ? 'raid' : 'service'} onChange={(e) => setIsRaid(e.target.value === 'raid')}>
            <option value="service">Ordered on its own</option>
            <option value="raid">By the seat, in raid runs</option>
          </select>
          {isRaid && (
            <p className="text-xs text-gray-500 mt-1">
              It is only sold in the runs that you schedule in Raid Runs. The other pages show what its cheapest seat costs and lead there.
            </p>
          )}
        </div>
        {isRaid ? (
          <>
            <div>
              <label htmlFor="service-raid-players" className="block text-sm mb-1">Players that fit in the raid</label>
              <input
                id="service-raid-players" type="number" name="raid_max_players" className="input" min={3} max={40} required
                defaultValue={editingService?.raid_max_players ?? 30}
              />
              <p className="text-xs text-gray-500 mt-1">The seats and the boosters of a run together are not more than these. 40 at most</p>
            </div>
            <RaidPriceFields rows={priceRows} onChange={setPriceRows} />
          </>
        ) : (
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="block text-sm mb-1">Price EU (gold)</label>
            <input type="number" name="price_eu" className="input" defaultValue={editingService?.price_eu ?? 0} />
          </div>
          <div>
            <label className="block text-sm mb-1">Price US (gold)</label>
            <input type="number" name="price_us" className="input" defaultValue={editingService?.price_us ?? 0} />
          </div>
          <div>
            <label className="block text-sm mb-1">Price KR (gold)</label>
            <input type="number" name="price_kr" className="input" defaultValue={editingService?.price_kr ?? 0} />
          </div>
          <div>
            <label className="block text-sm mb-1">Price TW (gold)</label>
            <input type="number" name="price_tw" className="input" defaultValue={editingService?.price_tw ?? 0} />
          </div>
        </div>
        )}
        <div>
          <label className="block text-sm mb-1">Expected Duration (minutes)</label>
          <input type="number" name="estimated_minutes" className="input" min="1" defaultValue={editingService?.estimated_minutes ?? ''} placeholder="e.g. 60" />
          <p className="text-xs text-gray-500 mt-1">How long the service typically takes to complete</p>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="block text-sm mb-1">Status</label>
            <select name="is_active" className="select" defaultValue={editingService ? (editingService.is_active ? 'true' : 'false') : 'true'}>
              <option value="true">Active</option>
              <option value="false">Inactive</option>
            </select>
          </div>
          <div>
            <label className="block text-sm mb-1">Sort Order</label>
            <input type="number" name="sort_order" className="input" defaultValue={editingService?.sort_order ?? 0} />
          </div>
        </div>
        {!isRaid && <TeamFields value={team} onChange={setTeam} />}
        <div className="flex space-x-3 pt-2">
          <button type="button" onClick={onClose} className="btn-secondary flex-1">
            Cancel
          </button>
          <button type="submit" className="btn-primary flex-1" disabled={createServiceMutation.isPending || updateServiceMutation.isPending}>
            {editingService ? 'Save Changes' : 'Create'}
          </button>
        </div>
      </form>
    </SlidePanel>
  )
}
