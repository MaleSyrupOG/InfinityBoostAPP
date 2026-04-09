import { Service, FlashSale } from '../../../services/api'
import { SlidePanel } from '../../../components/admin/shared'
import type { Toast } from '../../../components/admin/shared'
import { marketingApi } from '../../../services/api'

const DEFAULT_CATEGORIES = [
  { value: 'MYTHIC_PLUS', label: 'Mythic+' },
  { value: 'RAID', label: 'Raids' },
  { value: 'PVP', label: 'PvP' },
  { value: 'LEVELING', label: 'Leveling' },
  { value: 'ACHIEVEMENT', label: 'Achievements' },
]

interface FlashSaleFormProps {
  isOpen: boolean
  editingFlashSale: FlashSale | null
  allServices: Service[]
  onClose: () => void
  createFlashSaleMutation: {
    isPending: boolean
    mutate: (data: Parameters<typeof marketingApi.createFlashSale>[0]) => void
  }
  updateFlashSaleMutation: {
    isPending: boolean
    mutate: (args: { id: string; data: Parameters<typeof marketingApi.updateFlashSale>[1] }) => void
  }
  addToast: (toast: Omit<Toast, 'id'>) => void
}

export default function FlashSaleForm({
  isOpen,
  editingFlashSale,
  allServices,
  onClose,
  createFlashSaleMutation,
  updateFlashSaleMutation,
  addToast,
}: FlashSaleFormProps) {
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

          const startsAtLocal = formData.get('starts_at') as string
          const endsAtLocal = formData.get('ends_at') as string
          if (!startsAtLocal || !endsAtLocal) {
            addToast({ type: 'error', title: 'Start and end times are required' })
            return
          }
          const startsAt = new Date(startsAtLocal).toISOString()
          const endsAt = new Date(endsAtLocal).toISOString()
          if (new Date(endsAt) <= new Date(startsAt)) {
            addToast({ type: 'error', title: 'End time must be after start time' })
            return
          }

          const discountValue = parseFloat(formData.get('discount_value') as string) || 0
          if (discountValue <= 0) {
            addToast({ type: 'error', title: 'Discount value must be greater than 0' })
            return
          }

          const appliesTo = formData.get('applies_to') as string
          const category = appliesTo === 'category' ? formData.get('category') as string : undefined
          const serviceIds = appliesTo === 'services'
            ? (formData.getAll('service_ids') as string[])
            : undefined

          if (appliesTo === 'category' && !category) {
            addToast({ type: 'error', title: 'Select a category for category-scoped sale' })
            return
          }
          if (appliesTo === 'services' && (!serviceIds || serviceIds.length === 0)) {
            addToast({ type: 'error', title: 'Select at least one service for service-scoped sale' })
            return
          }

          const maxUses = parseInt(formData.get('max_uses') as string) || undefined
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
            })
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
            })
          }
        }}
        className="space-y-4"
      >
        <div>
          <label className="block text-sm mb-1">Sale Name</label>
          <input type="text" name="name" className="input" defaultValue={editingFlashSale?.name} placeholder="e.g., Weekend M+ Sale" required />
        </div>
        <div>
          <label className="block text-sm mb-1">Description (optional)</label>
          <textarea name="description" className="input" rows={2} defaultValue={editingFlashSale?.description || ''} placeholder="Short description shown on the banner" />
        </div>
        <div>
          <label className="block text-sm mb-1">Banner Image URL (optional)</label>
          <input type="text" name="banner_image_url" className="input" defaultValue={editingFlashSale?.banner_image_url || ''} placeholder="https://example.com/banner.jpg" />
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="block text-sm mb-1">Discount Type</label>
            <select name="discount_type" className="select" defaultValue={editingFlashSale?.discount_type || 'percentage'} required>
              <option value="percentage">Percentage (%)</option>
              <option value="flat">Flat (gold)</option>
            </select>
          </div>
          <div>
            <label className="block text-sm mb-1">Discount Value</label>
            <input type="number" name="discount_value" className="input" defaultValue={editingFlashSale?.discount_value} placeholder="e.g., 15" required />
          </div>
        </div>
        <div>
          <label className="block text-sm mb-1">Applies To</label>
          <select name="applies_to" className="select" defaultValue={editingFlashSale?.applies_to || 'all'} required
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
          <label className="block text-sm mb-1">Category</label>
          <select name="category" className="select" defaultValue={editingFlashSale?.category || ''}>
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
            <label className="block text-sm mb-1">Start Time</label>
            <input
              type="datetime-local"
              name="starts_at"
              className="input"
              defaultValue={editingFlashSale ? editingFlashSale.starts_at.slice(0, 16) : ''}
              required
            />
          </div>
          <div>
            <label className="block text-sm mb-1">End Time</label>
            <input
              type="datetime-local"
              name="ends_at"
              className="input"
              defaultValue={editingFlashSale ? editingFlashSale.ends_at.slice(0, 16) : ''}
              required
            />
          </div>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="block text-sm mb-1">Max Uses (0 = unlimited)</label>
            <input type="number" name="max_uses" className="input" defaultValue={0} min={0} />
          </div>
          <div>
            <label className="block text-sm mb-1">Show on Homepage</label>
            <select name="show_on_homepage" className="select" defaultValue="true"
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
        <div data-field="priority-field">
          <label className="block text-sm mb-1">Homepage Priority (higher = shown first)</label>
          <input type="number" name="homepage_priority" className="input" defaultValue={0} />
        </div>
        {editingFlashSale && (
          <div>
            <label className="block text-sm mb-1">Status</label>
            <select name="is_active" className="select" defaultValue={editingFlashSale.is_active ? 'true' : 'false'}>
              <option value="true">Active</option>
              <option value="false">Inactive</option>
            </select>
          </div>
        )}
        <div className="text-xs text-gray-500 bg-wow-accent/20 rounded p-2">
          Overlapping flash sales with the same scope will be rejected. Reduce scope or adjust timing to avoid conflicts.
        </div>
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
