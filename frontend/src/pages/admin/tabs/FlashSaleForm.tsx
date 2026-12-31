import { useEffect, useState } from 'react'
import { categoryName, categoryOptions, FlashSale, Service } from '../../../services/api'
import { SlidePanel } from '../../../components/admin/shared'
import Field from '../../../components/ui/Field'
import { marketingApi } from '../../../services/api'
import { deadline } from '../../booster/shared/RollCountdown'
import { ON_OR_OFF } from './CatalogButtons'
import { fieldTime, readFieldTime } from './fieldTime'
import { apiReason } from '../../../utils/apiError'

interface SaveOptions {
  onError: (error: unknown) => void
}

interface FlashSaleFormProps {
  isOpen: boolean
  editingFlashSale: FlashSale | null
  allServices: Service[]
  onClose: () => void
  createFlashSaleMutation: {
    isPending: boolean
    mutate: (data: Parameters<typeof marketingApi.createFlashSale>[0], options: SaveOptions) => void
  }
  updateFlashSaleMutation: {
    isPending: boolean
    mutate: (args: { id: string; data: Parameters<typeof marketingApi.updateFlashSale>[1] }, options: SaveOptions) => void
  }
}

export default function FlashSaleForm({
  isOpen,
  editingFlashSale,
  allServices,
  onClose,
  createFlashSaleMutation,
  updateFlashSaleMutation,
}: FlashSaleFormProps) {
  const [error, setError] = useState<string | null>(null)
  useEffect(() => setError(null), [isOpen])
  // What some boxes depend on
  const [appliesTo, setAppliesTo] = useState('all')
  const [isOnHome, setIsOnHome] = useState(true)
  useEffect(() => {
    if (!isOpen) return
    setAppliesTo(editingFlashSale?.applies_to ?? 'all')
    setIsOnHome(editingFlashSale?.show_on_homepage ?? true)
  }, [isOpen, editingFlashSale])
  const saveOptions: SaveOptions = { onError: (err) => setError(apiReason(err, (err as Error).message)) }

  return (
    <SlidePanel
      isOpen={isOpen}
      onClose={onClose}
      title={editingFlashSale ? 'Edit Flash Sale' : 'Create Flash Sale'}
      width="lg"
    >
      <form
        onSubmit={(e) => {
          e.preventDefault()
          const form = e.target as HTMLFormElement
          const formData = new FormData(form)

          setError(null)

          if (!formData.get('starts_at') || !formData.get('ends_at')) {
            setError('Choose when it starts and when it ends.')
            return
          }
          const startsAt = readFieldTime(formData.get('starts_at') as string, editingFlashSale?.starts_at)
          const endsAt = readFieldTime(formData.get('ends_at') as string, editingFlashSale?.ends_at)
          if (deadline(endsAt) <= deadline(startsAt)) {
            setError('The end has to be after the start.')
            return
          }

          const discountValue = parseFloat(formData.get('discount_value') as string) || 0
          if (discountValue <= 0) {
            setError('The discount has to be more than 0.')
            return
          }

          const category = appliesTo === 'category' ? formData.get('category') as string : undefined
          const serviceIds = appliesTo === 'services'
            ? (formData.getAll('service_ids') as string[])
            : undefined

          if (appliesTo === 'category' && !category) {
            setError('Choose a category.')
            return
          }
          if (appliesTo === 'services' && (!serviceIds || serviceIds.length === 0)) {
            setError('Choose at least one service.')
            return
          }

          const maxUses = parseInt(formData.get('max_uses') as string) || 0
          const showOnHomepage = isOnHome
          const homepagePriority = showOnHomepage ? (parseInt(formData.get('homepage_priority') as string) || 0) : undefined

          if (editingFlashSale) {
            updateFlashSaleMutation.mutate({
              id: editingFlashSale.id,
              data: {
                name: formData.get('name') as string,
                // Empty is sent too: it takes off the one that the sale had.
                description: (formData.get('description') as string) || null,
                banner_image_url: (formData.get('banner_image_url') as string) || null,
                discount_type: formData.get('discount_type') as string,
                discount_value: discountValue,
                applies_to: appliesTo,
                category,
                service_ids: serviceIds,
                starts_at: startsAt,
                ends_at: endsAt,
                is_active: (formData.get('is_active') as string) === 'true',
                max_uses: maxUses,
                show_on_homepage: showOnHomepage,
                homepage_priority: homepagePriority,
              },
            }, saveOptions)
          } else {
            createFlashSaleMutation.mutate({
              name: formData.get('name') as string,
              description: (formData.get('description') as string) || undefined,
              banner_image_url: (formData.get('banner_image_url') as string) || undefined,
              discount_type: formData.get('discount_type') as string,
              discount_value: discountValue,
              applies_to: appliesTo,
              category,
              service_ids: serviceIds,
              starts_at: startsAt,
              ends_at: endsAt,
              max_uses: maxUses,
              show_on_homepage: showOnHomepage,
              homepage_priority: homepagePriority,
            }, saveOptions)
          }
        }}
        className="space-y-4"
      >
        <Field label="Sale Name" required>
          {(control) => <input {...control} type="text" name="name" className="input" defaultValue={editingFlashSale?.name} placeholder="e.g., Weekend M+ Sale" required />}
        </Field>
        <Field label="Description" optional>
          {(control) => <textarea {...control} name="description" className="input" rows={2} defaultValue={editingFlashSale?.description || ''} placeholder="Short description for the banner" />}
        </Field>
        <Field label="Banner Image URL" optional>
          {(control) => <input {...control} type="text" name="banner_image_url" className="input" defaultValue={editingFlashSale?.banner_image_url || ''} placeholder="https://example.com/banner.jpg" />}
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Discount Type" required>
            {(control) => (
              <select {...control} name="discount_type" className="select" defaultValue={editingFlashSale?.discount_type || 'percentage'} required>
                <option value="percentage">Percentage (%)</option>
                <option value="flat">Flat (gold)</option>
              </select>
            )}
          </Field>
          <Field label="Discount Value" required>
            {(control) => <input {...control} type="number" name="discount_value" className="input" defaultValue={editingFlashSale?.discount_value} placeholder="e.g., 15" required />}
          </Field>
        </div>
        <Field label="Applies To" required>
          {(control) => (
            <select {...control} name="applies_to" className="select" value={appliesTo} onChange={(e) => setAppliesTo(e.target.value)} required>
              <option value="all">All Services</option>
              <option value="category">One Category</option>
              <option value="services">Some Services</option>
            </select>
          )}
        </Field>
        {appliesTo === 'category' && (
          <Field label="Category" required>
            {(control) => (
              <select {...control} name="category" className="select" defaultValue={editingFlashSale?.category || ''}>
                <option value="">Choose a category</option>
                {categoryOptions().map(opt => (
                  <option key={opt.value} value={opt.value}>{opt.label}</option>
                ))}
              </select>
            )}
          </Field>
        )}
        {appliesTo === 'services' && (
          <div role="group" aria-labelledby="sale-services">
            <div id="sale-services" className="text-sm font-medium mb-1">Services <span className="text-red-400" aria-hidden="true">*</span></div>
            <div className="bg-wow-accent rounded-lg p-3 max-h-48 overflow-y-auto">
              {allServices.filter(s => s.is_active).length === 0 ? (
                <p className="text-gray-400 text-sm">No services that are on</p>
              ) : (
                allServices.filter(s => s.is_active).map(service => (
                  <label key={service.id} className="flex items-center gap-2 py-1 cursor-pointer hover:bg-wow-card/50 px-2 rounded">
                    <input type="checkbox" name="service_ids" value={service.id} defaultChecked={editingFlashSale?.service_ids?.includes(service.id)} />
                    <span>{service.name}</span>
                    <span className="text-gray-400 text-sm">({categoryName(service.category)})</span>
                  </label>
                ))
              )}
            </div>
          </div>
        )}
        {/* Side by side where the day and its hour fit */}
        <div className="@container">
          <div className="grid @md:grid-cols-2 gap-3">
            {([['Start Time', 'starts_at'], ['End Time', 'ends_at']] as const).map(([label, name]) => (
              <Field key={name} label={label} required>
                {(control) => <input {...control} type="datetime-local" name={name} className="input" defaultValue={editingFlashSale ? fieldTime(editingFlashSale[name]) : ''} required />}
              </Field>
            ))}
          </div>
          <p className="mt-2 text-xs text-gray-400">In your local time: {Intl.DateTimeFormat().resolvedOptions().timeZone}</p>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Max Uses" optional hint="0 means no limit.">
            {(control) => <input {...control} type="number" name="max_uses" className="input" defaultValue={editingFlashSale?.max_uses ?? 0} min={0} />}
          </Field>
          <Field label="Show on Home" required>
            {(control) => (
              <select {...control} name="show_on_homepage" className="select" value={String(isOnHome)} onChange={(e) => setIsOnHome(e.target.value === 'true')}>
                <option value="true">Yes</option>
                <option value="false">No</option>
              </select>
            )}
          </Field>
        </div>
        {isOnHome && (
          <Field label="Place on Home" optional hint="The highest goes first.">
            {(control) => <input {...control} type="number" name="homepage_priority" className="input" defaultValue={editingFlashSale?.homepage_priority ?? 0} />}
          </Field>
        )}
        {editingFlashSale && (
          <Field label="Status" required>
            {(control) => (
              <select {...control} name="is_active" className="select" defaultValue={String(!!editingFlashSale.is_active)}>
                {ON_OR_OFF.map(([value, name]) => <option key={value} value={value}>{name}</option>)}
              </select>
            )}
          </Field>
        )}
        <p className="text-xs text-gray-400">If another sale of the same services is on at that time, this one is refused.</p>
        {error && (
          <div role="alert" className="text-sm text-red-400 bg-red-500/10 border border-red-500/30 rounded p-2">
            {error}
          </div>
        )}
        <div className="flex gap-3 pt-2">
          <button type="button" onClick={onClose} className="btn-secondary flex-1">
            Cancel
          </button>
          <button type="submit" disabled={createFlashSaleMutation.isPending || updateFlashSaleMutation.isPending} className="btn-primary flex-1">
            {editingFlashSale
              ? (updateFlashSaleMutation.isPending ? 'Saving...' : 'Save Changes')
              : (createFlashSaleMutation.isPending ? 'Creating...' : 'Create Flash Sale')
            }
          </button>
        </div>
      </form>
    </SlidePanel>
  )
}
