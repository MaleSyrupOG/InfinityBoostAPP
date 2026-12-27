import { useEffect, useState } from 'react'
import { formatGold } from '../../../utils/format'
import { Service, Game, API_URL } from '../../../services/api'
import { SlidePanel } from '../../../components/admin/shared'
import { deadline } from '../../booster/shared/RollCountdown'
import { fieldTime, readFieldTime } from './fieldTime'

interface BundleFormProps {
  isOpen: boolean
  editingBundle: any
  games: Game[]
  allServices: Service[]
  bundleFormGameId: string
  setBundleFormGameId: (v: string) => void
  onClose: () => void
  createBundleMutation: {
    isPending: boolean
    mutate: (data: any) => void
  }
  updateBundleMutation: {
    isPending: boolean
    mutate: (args: { id: string; data: any }) => void
  }
  uploadBundleImageMutation: {
    isPending: boolean
    mutate: (args: { id: string; file: File }, options?: any) => void
  }
  deleteBundleImageMutation: {
    mutate: (id: string) => void
  }
  setEditingBundle: (v: any) => void
}

export default function BundleForm({
  isOpen,
  editingBundle,
  games,
  allServices,
  bundleFormGameId,
  setBundleFormGameId,
  onClose,
  createBundleMutation,
  updateBundleMutation,
  uploadBundleImageMutation,
  deleteBundleImageMutation,
  setEditingBundle,
}: BundleFormProps) {
  const [error, setError] = useState<string | null>(null)
  useEffect(() => setError(null), [isOpen])

  return (
    <SlidePanel
      isOpen={isOpen}
      onClose={onClose}
      title={editingBundle ? 'Edit Bundle' : 'Create New Bundle'}
      width="xl"
    >
      <form
        onSubmit={(e) => {
          e.preventDefault()
          const form = e.target as HTMLFormElement
          const formData = new FormData(form)
          const selectedServices = (formData.getAll('service_ids') as string[]).map(id => ({
            service_id: id,
            quantity: 1
          }))
          // An empty date or a limit of 0 is sent too: it takes off the one that the bundle had.
          const readDate = (field: 'starts_at' | 'ends_at') => {
            const value = formData.get(field) as string
            return value ? readFieldTime(value, editingBundle?.[field]) : null
          }
          const startsAt = readDate('starts_at')
          const endsAt = readDate('ends_at')
          if (startsAt && endsAt && deadline(endsAt) <= deadline(startsAt)) {
            setError('End time must be after start time')
            return
          }
          setError(null)
          const bundleData = {
            name: formData.get('name') as string,
            description: formData.get('description') as string,
            discount_type: formData.get('discount_type') as string,
            discount_value: parseInt(formData.get('discount_value') as string) || 0,
            service_items: selectedServices,
            price_eu: parseInt(formData.get('price_eu') as string) || 0,
            price_us: parseInt(formData.get('price_us') as string) || 0,
            price_kr: parseInt(formData.get('price_kr') as string) || 0,
            price_tw: parseInt(formData.get('price_tw') as string) || 0,
            starts_at: startsAt,
            ends_at: endsAt,
            max_purchases: parseInt(formData.get('max_purchases') as string) || 0,
            game_id: bundleFormGameId || null,
          }
          if (editingBundle) {
            updateBundleMutation.mutate({
              id: editingBundle.id,
              data: {
                ...bundleData,
                is_active: (formData.get('is_active') as string) === 'true',
              }
            })
          } else {
            createBundleMutation.mutate(bundleData)
          }
        }}
        className="space-y-4"
      >
        <div>
          <label className="block text-sm mb-1">Bundle Name</label>
          <input type="text" name="name" className="input" defaultValue={editingBundle?.name} placeholder="e.g., Weekly M+ Pack" required />
        </div>
        <div>
          <label className="block text-sm mb-1">Description</label>
          <textarea name="description" className="input" rows={3} defaultValue={editingBundle?.description} placeholder="Describe what's included in this bundle" required />
        </div>
        {editingBundle && (
          <div>
            <label className="block text-sm mb-1">Image</label>
            {editingBundle.image_url ? (
              <div className="relative inline-block w-full">
                <img
                  src={editingBundle.image_url.startsWith('http') ? editingBundle.image_url : `${API_URL}${editingBundle.image_url}`}
                  alt={editingBundle.name}
                  className="w-full h-32 object-cover rounded"
                />
                <button
                  type="button"
                  onClick={() => {
                    deleteBundleImageMutation.mutate(editingBundle.id)
                    setEditingBundle({ ...editingBundle, image_url: null })
                  }}
                  className="absolute top-2 right-2 bg-red-600 hover:bg-red-700 text-white px-2 py-1 rounded text-xs"
                >
                  Remove
                </button>
              </div>
            ) : (
              <label className="flex items-center justify-center w-full h-28 border-2 border-dashed border-gray-600 cursor-pointer hover:border-wow-gold transition-colors rounded bg-wow-card/30">
                <div className="text-center text-gray-400">
                  <div className="text-2xl mb-1">+</div>
                  <div className="text-xs">{uploadBundleImageMutation.isPending ? 'Uploading...' : 'Upload Image'}</div>
                </div>
                <input
                  type="file"
                  accept="image/*"
                  className="hidden"
                  onChange={(e) => {
                    const file = e.target.files?.[0]
                    if (file) {
                      uploadBundleImageMutation.mutate({ id: editingBundle.id, file }, {
                        onSuccess: (res: any) => {
                          setEditingBundle({ ...editingBundle, image_url: res.data.image_url })
                        }
                      })
                    }
                  }}
                />
              </label>
            )}
            <p className="text-xs text-gray-500 mt-1">Max 5 MB. JPEG, PNG, GIF, WebP. Save the bundle first, then upload an image.</p>
          </div>
        )}
        <div>
          <label className="block text-sm mb-1">Game</label>
          <select
            value={bundleFormGameId}
            onChange={(e) => setBundleFormGameId(e.target.value)}
            className="select"
          >
            <option value="">No game assigned</option>
            {games.map(g => (
              <option key={g.id} value={g.id}>
                {g.name}{g.subtitle ? ` - ${g.subtitle}` : ''}
              </option>
            ))}
          </select>
          <p className="text-xs text-gray-500 mt-1">Assign this bundle to a game. Filters the service list below.</p>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="block text-sm mb-1">Discount Type</label>
            <select name="discount_type" className="select" defaultValue={editingBundle?.discount_type || 'percentage'} required>
              <option value="percentage">Percentage (%)</option>
              <option value="flat">Flat (gold)</option>
            </select>
          </div>
          <div>
            <label className="block text-sm mb-1">Discount Value</label>
            <input type="number" name="discount_value" className="input" defaultValue={editingBundle?.discount_value} placeholder="e.g., 10" required />
          </div>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="block text-sm mb-1">Price EU (gold)</label>
            <input type="number" name="price_eu" className="input" defaultValue={editingBundle?.price_eu ?? 0} required />
          </div>
          <div>
            <label className="block text-sm mb-1">Price US (gold)</label>
            <input type="number" name="price_us" className="input" defaultValue={editingBundle?.price_us ?? 0} required />
          </div>
          <div>
            <label className="block text-sm mb-1">Price KR (gold)</label>
            <input type="number" name="price_kr" className="input" defaultValue={editingBundle?.price_kr} />
          </div>
          <div>
            <label className="block text-sm mb-1">Price TW (gold)</label>
            <input type="number" name="price_tw" className="input" defaultValue={editingBundle?.price_tw} />
          </div>
        </div>
        {editingBundle && (
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-sm mb-1">Status</label>
              <select name="is_active" className="select" defaultValue={editingBundle.is_active ? 'true' : 'false'}>
                <option value="true">Active</option>
                <option value="false">Inactive</option>
              </select>
            </div>
            <div>
              <label htmlFor="bundle-max_purchases" className="block text-sm mb-1">Max Purchases (0 = unlimited)</label>
              <input type="number" id="bundle-max_purchases" name="max_purchases" className="input" defaultValue={editingBundle.max_purchases || 0} min={0} />
            </div>
          </div>
        )}
        {!editingBundle && (
          <div>
            <label htmlFor="bundle-max_purchases" className="block text-sm mb-1">Max Purchases (optional, leave 0 for unlimited)</label>
            <input type="number" id="bundle-max_purchases" name="max_purchases" className="input" defaultValue="0" min={0} />
          </div>
        )}
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label htmlFor="bundle-starts_at" className="block text-sm mb-1">Start Time (optional)</label>
            <input
              type="datetime-local"
              id="bundle-starts_at" name="starts_at"
              className="input"
              defaultValue={editingBundle?.starts_at ? fieldTime(editingBundle.starts_at) : ''}
            />
          </div>
          <div>
            <label htmlFor="bundle-ends_at" className="block text-sm mb-1">End Time (optional)</label>
            <input
              type="datetime-local"
              id="bundle-ends_at" name="ends_at"
              className="input"
              defaultValue={editingBundle?.ends_at ? fieldTime(editingBundle.ends_at) : ''}
            />
          </div>
          <p className="col-span-2 text-xs text-gray-400">
            In your local time: {Intl.DateTimeFormat().resolvedOptions().timeZone}. Leave them empty to sell it at any time.
          </p>
        </div>
        <div className="text-xs text-gray-500 bg-wow-accent/20 rounded p-2">
          Tip: Bundle price should be less than the sum of included service prices to offer a real discount.
          The backend will warn if bundle price is not a discount for any region.
        </div>
        <div>
          <label className="block text-sm mb-1">Included Services</label>
          <div className="bg-wow-accent rounded p-3 max-h-64 overflow-y-auto">
            {(() => {
              const activeServices = allServices.filter(s => s.is_active)
              const filteredServices = bundleFormGameId
                ? activeServices.filter(s => s.game_id === bundleFormGameId)
                : activeServices
              if (filteredServices.length === 0) {
                return <p className="text-gray-400 text-sm">No services available{bundleFormGameId ? ' for this game' : ''}</p>
              }
              const gameGroups = new Map<string, Service[]>()
              for (const s of filteredServices) {
                const gameLabel = s.game
                  ? `${s.game.name}${s.game.subtitle ? ` - ${s.game.subtitle}` : ''}`
                  : 'Unassigned'
                if (!gameGroups.has(gameLabel)) gameGroups.set(gameLabel, [])
                gameGroups.get(gameLabel)!.push(s)
              }
              const groups = Array.from(gameGroups.entries())
              if (groups.length === 1) {
                return groups[0][1].map(service => (
                  <label key={service.id} className="flex items-center gap-2 py-1 cursor-pointer hover:bg-wow-card/50 px-2 rounded">
                    <input
                      type="checkbox"
                      name="service_ids"
                      value={service.id}
                      defaultChecked={editingBundle?.items?.some((item: any) => item.service_id === service.id)}
                      className="rounded"
                    />
                    <span>{service.name}</span>
                    <span className="text-wow-gold text-sm">
                      {[
                        service.price_eu > 0 && `EU: ${formatGold(service.price_eu)}`,
                        service.price_us > 0 && `US: ${formatGold(service.price_us)}`,
                        service.price_kr > 0 && `KR: ${formatGold(service.price_kr)}`,
                        service.price_tw > 0 && `TW: ${formatGold(service.price_tw)}`,
                      ].filter(Boolean).join(' | ')}
                    </span>
                  </label>
                ))
              }
              return groups.map(([gameLabel, gameServices]) => (
                <div key={gameLabel} className="mb-2">
                  <div className="text-xs font-semibold text-purple-400 uppercase tracking-wider px-2 py-1 border-b border-gray-700 mb-1">
                    {gameLabel}
                  </div>
                  {gameServices.map(service => (
                    <label key={service.id} className="flex items-center gap-2 py-1 cursor-pointer hover:bg-wow-card/50 px-2 rounded">
                      <input
                        type="checkbox"
                        name="service_ids"
                        value={service.id}
                        defaultChecked={editingBundle?.items?.some((item: any) => item.service_id === service.id)}
                        className="rounded"
                      />
                      <span>{service.name}</span>
                      <span className="text-wow-gold text-sm">
                        {[
                          service.price_eu > 0 && `EU: ${formatGold(service.price_eu)}`,
                          service.price_us > 0 && `US: ${formatGold(service.price_us)}`,
                          service.price_kr > 0 && `KR: ${formatGold(service.price_kr)}`,
                          service.price_tw > 0 && `TW: ${formatGold(service.price_tw)}`,
                        ].filter(Boolean).join(' | ')}
                      </span>
                    </label>
                  ))}
                </div>
              ))
            })()}
          </div>
        </div>
        {error && (
          <div role="alert" className="text-sm text-red-400 bg-red-500/10 border border-red-500/30 rounded p-2">
            {error}
          </div>
        )}
        <div className="flex space-x-3 pt-2">
          <button type="button" onClick={onClose} className="btn-secondary flex-1">
            Cancel
          </button>
          <button type="submit" disabled={createBundleMutation.isPending || updateBundleMutation.isPending} className="btn-primary flex-1">
            {editingBundle
              ? (updateBundleMutation.isPending ? 'Saving...' : 'Save Changes')
              : (createBundleMutation.isPending ? 'Creating...' : 'Create Bundle')
            }
          </button>
        </div>
      </form>
    </SlidePanel>
  )
}
