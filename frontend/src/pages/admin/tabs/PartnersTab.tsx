import PageTitle from '../../../components/PageTitle'
import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { api } from '../../../services/api/client'
import { DataTable, type Column } from '../../../components/admin/shared/DataTable'
import { ConfirmAction } from '../../../components/admin/shared/ConfirmAction'
import { SlidePanel } from '../../../components/admin/shared/SlidePanel'
import { Copy, ShieldAlert, ShieldCheck } from 'lucide-react'
import { apiReason } from '../../../utils/apiError'
import { copy } from '../../../utils/copy'
import { formatDate } from '../../../utils/format'
import { formatLocalTime } from '../../../utils/orderTime'

interface Partner {
  id: string
  name: string
  permissions: string[]
  rate_limit_per_minute: number
  max_unpaid_orders: number
  is_active: boolean
  created_at: string
  revoked_at: string | null
  last_used_at: string | null
  order_count: number
  /** The ones that count for max_unpaid_orders. */
  unpaid_orders: number
}

interface CreatePartnerResponse extends Partner {
  api_key: string
}

const AVAILABLE_SCOPES = ['catalog:read', 'orders:create', 'orders:read']

/** With the limits of the API, which gives 20 to who has no other number. */
function UnpaidOrdersField({ value = 20 }: { value?: number }) {
  return (
    <div>
      <label htmlFor="max-unpaid-orders" className="block text-sm mb-1">Unpaid Orders at Once</label>
      <input
        id="max-unpaid-orders" name="max_unpaid_orders" type="number" className="input w-full" defaultValue={value} min={1} max={500} required
        aria-describedby="max-unpaid-orders-hint"
      />
      <p id="max-unpaid-orders-hint" className="text-xs text-gray-400 mt-1">
        Each one has a payment ticket in Discord, whose category takes 50 from everybody.
      </p>
    </div>
  )
}

export default function PartnersTab() {
  const queryClient = useQueryClient()
  const [showCreate, setShowCreate] = useState(false)
  const [editingPartner, setEditingPartner] = useState<Partner | null>(null)
  const [newApiKey, setNewApiKey] = useState<string | null>(null)
  const [revokeTarget, setRevokeTarget] = useState<Partner | null>(null)

  const partnersQuery = useQuery({
    queryKey: ['admin-partners'],
    queryFn: () => api.get<Partner[]>('/admin/partners'),
  })
  const partners = partnersQuery.data?.data ?? []

  const createMutation = useMutation({
    mutationFn: (body: { name: string; permissions: string[]; rate_limit_per_minute: number; max_unpaid_orders: number }) =>
      api.post<CreatePartnerResponse>('/admin/partners', body),
    onSuccess: (res) => {
      setNewApiKey(res.data.api_key)
      queryClient.invalidateQueries({ queryKey: ['admin-partners'] })
      toast.success(`Partner "${res.data.name}" created`)
    },
    onError: (err: any) => toast.error(apiReason(err, 'Failed to create partner')),
  })

  const updateMutation = useMutation({
    mutationFn: ({ id, body }: { id: string; body: Record<string, unknown> }) =>
      api.put(`/admin/partners/${id}`, body),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-partners'] })
      setEditingPartner(null)
      toast.success('Partner updated')
    },
    onError: (err: any) => toast.error(apiReason(err, 'Failed to update')),
  })

  const revokeMutation = useMutation({
    mutationFn: (id: string) => api.delete(`/admin/partners/${id}`),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-partners'] })
      toast.success('Partner revoked')
    },
    onError: (err: any) => toast.error(apiReason(err, 'Failed to revoke')),
    onSettled: () => setRevokeTarget(null),
  })

  const handleCreate = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    const fd = new FormData(e.currentTarget)
    const scopes = AVAILABLE_SCOPES.filter((s) => fd.get(`scope-${s}`) === 'on')
    createMutation.mutate({
      name: fd.get('name') as string,
      permissions: scopes,
      rate_limit_per_minute: Number(fd.get('rate_limit') || 60),
      max_unpaid_orders: Number(fd.get('max_unpaid_orders')),
    })
  }

  const handleUpdate = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    if (!editingPartner) return
    const fd = new FormData(e.currentTarget)
    const before = { ...editingPartner, permissions: AVAILABLE_SCOPES.filter((s) => editingPartner.permissions.includes(s)) }
    const written = {
      name: fd.get('name') as string,
      permissions: AVAILABLE_SCOPES.filter((s) => fd.get(`scope-${s}`) === 'on'),
      rate_limit_per_minute: Number(fd.get('rate_limit') || 60),
      max_unpaid_orders: Number(fd.get('max_unpaid_orders')),
    }
    // Only what changed: another admin can have saved the rest after this form was opened, and it would be put back
    const changed = Object.entries(written).filter(([field, value]) => String(value) !== String(before[field as keyof typeof written]))
    updateMutation.mutate({ id: editingPartner.id, body: Object.fromEntries(changed) })
  }

  const columns: Column<Partner>[] = [
    {
      key: 'name', header: 'Name', sortable: true,
      render: (row) => (
        <div className="flex items-center gap-2">
          {row.is_active ? <ShieldCheck className="w-4 h-4 text-green-400" /> : <ShieldAlert className="w-4 h-4 text-red-400" />}
          <span>{row.name}</span>
        </div>
      ),
    },
    {
      key: 'permissions', header: 'Scopes',
      render: (row) => (
        <div className="flex flex-wrap gap-1">
          {row.permissions.map((p) => (
            <span key={p} className="px-1.5 py-0.5 bg-blue-500/20 text-blue-400 text-[10px] rounded">{p}</span>
          ))}
        </div>
      ),
    },
    {
      key: 'order_count', header: 'Orders', sortable: true,
      render: (row) => <span className="font-mono">{row.order_count}</span>,
    },
    {
      key: 'unpaid_orders', header: 'Unpaid Orders', sortable: true,
      render: (row) => <span className="font-mono">{row.unpaid_orders} / {row.max_unpaid_orders}</span>,
    },
    {
      key: 'last_used_at', header: 'Last Used', sortable: true,
      render: (row) => row.last_used_at
        ? <span className="text-sm text-gray-400">{formatDate(row.last_used_at)}</span>
        : <span className="text-gray-500 text-sm">Never</span>,
    },
    {
      key: 'is_active', header: 'Status', sortable: true,
      render: (row) => row.is_active
        ? <span className="text-green-400 text-xs">Active</span>
        : <span className="text-red-400 text-xs">Revoked</span>,
    },
  ]

  return (
    <div className="space-y-6">
      <div className="flex justify-between items-center">
        <PageTitle />
        <button onClick={() => { setShowCreate(true); setNewApiKey(null) }} className="btn-primary text-sm">
          Create Partner
        </button>
      </div>

      <DataTable<Partner>
        columns={columns}
        data={partners}
        isLoading={partnersQuery.isLoading}
        from={{ query: partnersQuery, what: 'the API partners' }}
        searchPlaceholder="Search partners..."
        searchKeys={['name']}
        onRowClick={(row) => setEditingPartner(row)}
        emptyMessage="No API partners"
        emptyDescription="Create a partner to enable external API access."
        exportFilename="api-partners"
        actions={(row) => row.is_active ? (
          <button
            onClick={(e) => { e.stopPropagation(); setRevokeTarget(row) }}
            className="text-xs text-red-400 hover:text-red-300"
          >
            Revoke
          </button>
        ) : null}
      />

      <ConfirmAction
        isOpen={revokeTarget !== null}
        onConfirm={() => revokeTarget && revokeMutation.mutate(revokeTarget.id)}
        onCancel={() => setRevokeTarget(null)}
        title="Revoke Key"
        message={`The key of ${revokeTarget?.name} stops working at once, and it cannot be turned on again: they need a new partner with another key. The orders that they have made go on.`}
        confirmLabel="Revoke"
        isPending={revokeMutation.isPending}
      />

      {/* Create Partner Panel */}
      <SlidePanel isOpen={showCreate} onClose={() => setShowCreate(false)} title="Create API Partner">
        {newApiKey ? (
          <div className="space-y-4">
            <div className="bg-green-500/10 border border-green-500/30 rounded-lg p-4">
              <div className="text-sm text-green-400 font-semibold mb-2">API Key Created</div>
              <div className="text-xs text-gray-400 mb-2">Copy this key now — it will not be shown again.</div>
              <div className="flex items-center gap-2 bg-black/50 rounded p-2">
                <code className="text-xs text-white flex-1 break-all">{newApiKey}</code>
                <button
                  onClick={() => copy('Key', newApiKey)}
                  className="p-1 hover:bg-gray-700 rounded"
                  title="Copy to clipboard"
                >
                  <Copy className="w-4 h-4" />
                </button>
              </div>
            </div>
            <button onClick={() => { setShowCreate(false); setNewApiKey(null) }} className="btn-primary w-full">
              Done
            </button>
          </div>
        ) : (
          <form onSubmit={handleCreate} className="space-y-4">
            <div>
              <label className="block text-sm mb-1">Partner Name</label>
              <input name="name" className="input w-full" required maxLength={100} placeholder="e.g., Community XYZ" />
            </div>
            <div>
              <label className="block text-sm mb-2">Permissions</label>
              {AVAILABLE_SCOPES.map((scope) => (
                <label key={scope} className="flex items-center gap-2 mb-1.5">
                  <input type="checkbox" name={`scope-${scope}`} defaultChecked={scope === 'catalog:read'} className="rounded" />
                  <span className="text-sm">{scope}</span>
                </label>
              ))}
            </div>
            <div>
              <label className="block text-sm mb-1">Rate Limit (req/min)</label>
              <input name="rate_limit" type="number" className="input w-full" defaultValue={60} min={1} max={10000} />
            </div>
            <UnpaidOrdersField />
            <button type="submit" disabled={createMutation.isPending} className="btn-primary w-full">
              {createMutation.isPending ? 'Creating...' : 'Create Partner'}
            </button>
          </form>
        )}
      </SlidePanel>

      {/* Edit Partner Panel */}
      <SlidePanel isOpen={!!editingPartner} onClose={() => setEditingPartner(null)} title={`Edit: ${editingPartner?.name || ''}`}>
        {editingPartner && (
          <form onSubmit={handleUpdate} className="space-y-4">
            <div>
              <label className="block text-sm mb-1">Partner Name</label>
              <input name="name" className="input w-full" defaultValue={editingPartner.name} required maxLength={100} />
            </div>
            <div>
              <label className="block text-sm mb-2">Permissions</label>
              {AVAILABLE_SCOPES.map((scope) => (
                <label key={scope} className="flex items-center gap-2 mb-1.5">
                  <input
                    type="checkbox"
                    name={`scope-${scope}`}
                    defaultChecked={editingPartner.permissions.includes(scope)}
                    className="rounded"
                  />
                  <span className="text-sm">{scope}</span>
                </label>
              ))}
            </div>
            <div>
              <label className="block text-sm mb-1">Rate Limit (req/min)</label>
              <input name="rate_limit" type="number" className="input w-full" defaultValue={editingPartner.rate_limit_per_minute} min={1} max={10000} />
            </div>
            <UnpaidOrdersField value={editingPartner.max_unpaid_orders} />

            <div className="pt-2 border-t border-gray-700 text-xs text-gray-400 space-y-1">
              <div>Created: {formatLocalTime(editingPartner.created_at)}</div>
              <div>Last used: {editingPartner.last_used_at ? formatLocalTime(editingPartner.last_used_at) : 'Never'}</div>
              <div>Orders: {editingPartner.order_count}</div>
              {editingPartner.revoked_at && <div className="text-red-400">Revoked: {formatLocalTime(editingPartner.revoked_at)}</div>}
            </div>

            <button type="submit" disabled={updateMutation.isPending || !editingPartner.is_active} className="btn-primary w-full">
              {updateMutation.isPending ? 'Saving...' : 'Save Changes'}
            </button>
          </form>
        )}
      </SlidePanel>
    </div>
  )
}
