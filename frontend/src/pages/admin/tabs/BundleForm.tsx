import { useEffect, useState, type ReactNode } from 'react'
import { Service, Game } from '../../../services/api'
import { SlidePanel } from '../../../components/admin/shared'
import Field from '../../../components/ui/Field'
import { REGIONS, REGION_LABELS } from '../../../types/region'
import { deadline } from '../../booster/shared/RollCountdown'
import BundleServices, { readIncludedServices } from './BundleServices'
import { ON_OR_OFF } from './CatalogButtons'
import { ImageField } from './CatalogImage'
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
  /** Of one that is saved. */
  image: ReactNode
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
  image,
}: BundleFormProps) {
  const [error, setError] = useState<string | null>(null)
  useEffect(() => setError(null), [isOpen])

  return (
    <SlidePanel
      isOpen={isOpen}
      onClose={onClose}
      title={editingBundle ? 'Edit Bundle' : 'Create Bundle'}
      width="xl"
    >
      <form
        onSubmit={(e) => {
          e.preventDefault()
          const form = e.target as HTMLFormElement
          const formData = new FormData(form)
          const selectedServices = readIncludedServices(formData)
          if (selectedServices.length === 0) {
            setError('Choose at least one service.')
            return
          }
          // An empty date or a limit of 0 is sent too: it takes off the one that the bundle had.
          const readDate = (field: 'starts_at' | 'ends_at') => {
            const value = formData.get(field) as string
            return value ? readFieldTime(value, editingBundle?.[field]) : null
          }
          const startsAt = readDate('starts_at')
          const endsAt = readDate('ends_at')
          if (startsAt && endsAt && deadline(endsAt) <= deadline(startsAt)) {
            setError('The end has to be after the start.')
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
        <Field label="Bundle Name" required>
          {(control) => <input {...control} type="text" name="name" className="input" defaultValue={editingBundle?.name} placeholder="e.g., Weekly M+ Pack" required />}
        </Field>
        <Field label="Description" required>
          {(control) => <textarea {...control} name="description" className="input" rows={3} defaultValue={editingBundle?.description} placeholder="What is in it" required />}
        </Field>
        <ImageField>{image}</ImageField>
        <Field label="Game" optional hint="Only this game's services are listed below.">
          {(control) => (
            <select {...control} value={bundleFormGameId} onChange={(e) => setBundleFormGameId(e.target.value)} className="select">
              <option value="">No game</option>
              {games.map(g => (
                <option key={g.id} value={g.id}>
                  {g.name}{g.subtitle ? ` - ${g.subtitle}` : ''}
                </option>
              ))}
            </select>
          )}
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Discount Type" required>
            {(control) => (
              <select {...control} name="discount_type" className="select" defaultValue={editingBundle?.discount_type || 'percentage'} required>
                <option value="percentage">Percentage (%)</option>
                <option value="flat">Flat (gold)</option>
              </select>
            )}
          </Field>
          <Field label="Discount Value" required>
            {(control) => <input {...control} type="number" name="discount_value" className="input" defaultValue={editingBundle?.discount_value} placeholder="e.g., 10" required />}
          </Field>
        </div>
        <div className="grid grid-cols-2 gap-3">
          {REGIONS.map((region) => (
            <Field key={region} label={`Price ${REGION_LABELS[region]} (gold)`}>
              {(control) => <input {...control} type="number" name={`price_${region}`} className="input" defaultValue={editingBundle?.[`price_${region}`] ?? 0} />}
            </Field>
          ))}
        </div>
        <p className="text-xs text-gray-400">Leave 0 where it is not sold. You get a warning if the bundle does not cost less than its services in some region.</p>
        <div className={editingBundle ? 'grid grid-cols-2 gap-3' : undefined}>
          {editingBundle && (
            <Field label="Status" required>
              {(control) => (
                <select {...control} name="is_active" className="select" defaultValue={String(!!editingBundle.is_active)}>
                  {ON_OR_OFF.map(([value, name]) => <option key={value} value={value}>{name}</option>)}
                </select>
              )}
            </Field>
          )}
          <Field label="Max Purchases" optional hint="0 means no limit.">
            {(control) => <input {...control} type="number" name="max_purchases" className="input" defaultValue={editingBundle?.max_purchases || 0} min={0} />}
          </Field>
        </div>
        {/* Side by side where the day and its hour fit */}
        <div className="@container">
          <div className="grid @md:grid-cols-2 gap-3">
            {([['Start Time', 'starts_at'], ['End Time', 'ends_at']] as const).map(([label, name]) => (
              <Field key={name} label={label} optional>
                {(control) => <input {...control} type="datetime-local" name={name} className="input" defaultValue={editingBundle?.[name] ? fieldTime(editingBundle[name]) : ''} />}
              </Field>
            ))}
          </div>
          <p className="mt-2 text-xs text-gray-400">
            In your local time: {Intl.DateTimeFormat().resolvedOptions().timeZone}. Leave them empty to sell it at any time.
          </p>
        </div>
        <div role="group" aria-labelledby="bundle-services">
          <div id="bundle-services" className="text-sm font-medium mb-1">Included Services <span className="text-red-400" aria-hidden="true">*</span></div>
          <BundleServices items={editingBundle?.items ?? []} allServices={allServices} gameId={bundleFormGameId} />
        </div>
        {error && (
          <div role="alert" className="text-sm text-red-400 bg-red-500/10 border border-red-500/30 rounded p-2">
            {error}
          </div>
        )}
        <div className="flex gap-3 pt-2">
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
