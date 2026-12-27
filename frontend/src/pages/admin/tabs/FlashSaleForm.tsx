import { useEffect, useState } from 'react'
import { Service, FlashSale } from '../../../services/api'
import { SlidePanel } from '../../../components/admin/shared'
import { marketingApi } from '../../../services/api'
import { deadline } from '../../booster/shared/RollCountdown'
import { flashSaleError } from './useServicesTabMutations'

const DEFAULT_CATEGORIES = [
  { value: 'MYTHIC_PLUS', label: 'Mythic+' },
  { value: 'RAID', label: 'Raids' },
  { value: 'PVP', label: 'PvP' },
  { value: 'LEVELING', label: 'Leveling' },
  { value: 'ACHIEVEMENT', label: 'Achievements' },
]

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

/** A time of the API as a date field takes it, on the clock of whoever reads it. */
function fieldTime(value: string): string {
  const time = deadline(value)
  return new Date(time.getTime() - time.getTimezoneOffset() * 60000).toISOString().slice(0, 16)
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
  const showsOnHomepage = editingFlashSale?.show_on_homepage ?? true
  const saveOptions: SaveOptions = { onError: (err) => setError(flashSaleError(err)) }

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
            setError('Start and end times are required')
            return
          }
          // A date that nobody touched goes back as it came. The field does not say it whole: it has no
          // seconds, and one hour in October happens twice.
          const readTime = (field: 'starts_at' | 'ends_at') => {
            const value = formData.get(field) as string
            const saved = editingFlashSale?.[field]
            return saved && value === fieldTime(saved) ? saved : new Date(value).toISOString()
          }
          const startsAt = readTime('starts_at')
          const endsAt = readTime('ends_at')
          if (deadline(endsAt) <= deadline(startsAt)) {
            setError('End time must be after start time')
            return
          }

          const discountValue = parseFloat(formData.get('discount_value') as string) || 0
          if (discountValue <= 0) {
            setError('Discount value must be greater than 0')
            return
          }

          const appliesTo = formData.get('applies_to') as string
          const category = appliesTo === 'category' ? formData.get('category') as string : undefined
          const serviceIds = appliesTo === 'services'
            ? (formData.getAll('service_ids') as string[])
            : undefined

          if (appliesTo === 'category' && !category) {
            setError('Select a category for category-scoped sale')
            return
          }
          if (appliesTo === 'services' && (!serviceIds || serviceIds.length === 0)) {
            setError('Select at least one service for service-scoped sale')
            return
          }

          const maxUses = parseInt(formData.get('max_uses') as string) || 0
          const showOnHomepage = (formData.get('show_on_homepage') as string) === 'true'
          const homepagePriority = showOnHomepage ? (parseInt(formData.get('homepage_priority') as string) || 0) : undefined

          if (editingFlashSale) {
            updateFlashSaleMutation.mutate({
              id: editingFlashSale.id,
              data: {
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
        <div>
          <label htmlFor="sale-name" className="block text-sm mb-1">Sale Name</label>
          <input type="text" id="sale-name" name="name" className="input" defaultValue={editingFlashSale?.name} placeholder="e.g., Weekend M+ Sale" required />
        </div>
        <div>
          <label htmlFor="sale-description" className="block text-sm mb-1">Description (optional)</label>
          <textarea id="sale-description" name="description" className="input" rows={2} defaultValue={editingFlashSale?.description || ''} placeholder="Short description shown on the banner" />
        </div>
        <div>
          <label htmlFor="sale-banner_image_url" className="block text-sm mb-1">Banner Image URL (optional)</label>
          <input type="text" id="sale-banner_image_url" name="banner_image_url" className="input" defaultValue={editingFlashSale?.banner_image_url || ''} placeholder="https://example.com/banner.jpg" />
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label htmlFor="sale-discount_type" className="block text-sm mb-1">Discount Type</label>
            <select id="sale-discount_type" name="discount_type" className="select" defaultValue={editingFlashSale?.discount_type || 'percentage'} required>
              <option value="percentage">Percentage (%)</option>
              <option value="flat">Flat (gold)</option>
            </select>
          </div>
          <div>
            <label htmlFor="sale-discount_value" className="block text-sm mb-1">Discount Value</label>
            <input type="number" id="sale-discount_value" name="discount_value" className="input" defaultValue={editingFlashSale?.discount_value} placeholder="e.g., 15" required />
          </div>
        </div>
        <div>
          <label htmlFor="sale-applies_to" className="block text-sm mb-1">Applies To</label>
          <select id="sale-applies_to" name="applies_to" className="select" defaultValue={editingFlashSale?.applies_to || 'all'} required
            onChange={(e) => {
              const form = e.target.form
              if (!form) return
              const catField = form.querySelector('[data-field="category-field"]') as HTMLElement
              const svcField = form.querySelector('[data-field="services-field"]') as HTMLElement
              if (catField) catField.style.display = e.target.value === 'category' ? '' : 'none'
              if (svcField) svcField.style.display = e.target.value === 'services' ? '' : 'none'
            }}
          >
            <option value="all">All Services</option>
            <option value="category">Specific Category</option>
            <option value="services">Specific Services</option>
          </select>
        </div>
        <div data-field="category-field" style={{ display: (editingFlashSale?.applies_to === 'category') ? '' : 'none' }}>
          <label htmlFor="sale-category" className="block text-sm mb-1">Category</label>
          <select id="sale-category" name="category" className="select" defaultValue={editingFlashSale?.category || ''}>
            <option value="">Select category...</option>
            {DEFAULT_CATEGORIES.map(opt => (
              <option key={opt.value} value={opt.value}>{opt.label}</option>
            ))}
          </select>
        </div>
        <div data-field="services-field" style={{ display: (editingFlashSale?.applies_to === 'services') ? '' : 'none' }}>
          <label className="block text-sm mb-1">Select Services</label>
          <div className="bg-wow-accent rounded p-3 max-h-48 overflow-y-auto">
            {allServices.filter(s => s.is_active).length === 0 ? (
              <p className="text-gray-400 text-sm">No active services available</p>
            ) : (
              allServices.filter(s => s.is_active).map(service => (
                <label key={service.id} className="flex items-center gap-2 py-1 cursor-pointer hover:bg-wow-card/50 px-2 rounded">
                  <input
                    type="checkbox"
                    name="service_ids"
                    value={service.id}
                    defaultChecked={editingFlashSale?.service_ids?.includes(service.id)}
                    className="rounded"
                  />
                  <span>{service.name}</span>
                  <span className="text-gray-400 text-sm">({service.category})</span>
                </label>
              ))
            )}
          </div>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label htmlFor="sale-starts_at" className="block text-sm mb-1">Start Time</label>
            <input
              type="datetime-local"
              id="sale-starts_at" name="starts_at"
              className="input"
              defaultValue={editingFlashSale ? fieldTime(editingFlashSale.starts_at) : ''}
              required
            />
          </div>
          <div>
            <label htmlFor="sale-ends_at" className="block text-sm mb-1">End Time</label>
            <input
              type="datetime-local"
              id="sale-ends_at" name="ends_at"
              className="input"
              defaultValue={editingFlashSale ? fieldTime(editingFlashSale.ends_at) : ''}
              required
            />
          </div>
          <p className="col-span-2 text-xs text-gray-400">
            In your local time: {Intl.DateTimeFormat().resolvedOptions().timeZone}
          </p>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label htmlFor="sale-max_uses" className="block text-sm mb-1">Max Uses (0 = unlimited)</label>
            <input type="number" id="sale-max_uses" name="max_uses" className="input" defaultValue={editingFlashSale?.max_uses ?? 0} min={0} />
          </div>
          <div>
            <label htmlFor="sale-show_on_homepage" className="block text-sm mb-1">Show on Homepage</label>
            <select id="sale-show_on_homepage" name="show_on_homepage" className="select" defaultValue={showsOnHomepage ? 'true' : 'false'}
              onChange={(e) => {
                const form = e.target.form
                if (!form) return
                const prioField = form.querySelector('[data-field="priority-field"]') as HTMLElement
                if (prioField) prioField.style.display = e.target.value === 'true' ? '' : 'none'
              }}
            >
              <option value="true">Yes</option>
              <option value="false">No</option>
            </select>
          </div>
        </div>
        <div data-field="priority-field" style={{ display: showsOnHomepage ? '' : 'none' }}>
          <label htmlFor="sale-homepage_priority" className="block text-sm mb-1">Homepage Priority (higher = shown first)</label>
          <input type="number" id="sale-homepage_priority" name="homepage_priority" className="input" defaultValue={editingFlashSale?.homepage_priority ?? 0} />
        </div>
        {editingFlashSale && (
          <div>
            <label htmlFor="sale-is_active" className="block text-sm mb-1">Status</label>
            <select id="sale-is_active" name="is_active" className="select" defaultValue={editingFlashSale.is_active ? 'true' : 'false'}>
              <option value="true">Active</option>
              <option value="false">Inactive</option>
            </select>
          </div>
        )}
        <div className="text-xs text-gray-500 bg-wow-accent/20 rounded p-2">
          Overlapping flash sales with the same scope will be rejected. Reduce scope or adjust timing to avoid conflicts.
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
