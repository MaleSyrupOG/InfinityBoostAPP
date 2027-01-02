import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { api } from '../../../services/api/client'
import PageHead, { CreateButton } from '../../../components/admin/PageHead'
import { DataTable, type Column } from '../../../components/admin/shared/DataTable'
import { ConfirmAction } from '../../../components/admin/shared/ConfirmAction'
import { DetailRow } from '../../../components/admin/shared/DetailRow'
import { SlidePanel } from '../../../components/admin/shared/SlidePanel'
import Field from '../../../components/ui/Field'
import StatusBadge from '../../../components/ui/StatusBadge'
import { Copy, ShieldAlert, ShieldCheck } from 'lucide-react'
import { apiReason } from '../../../utils/apiError'
import { PARTNER_PERMISSIONS } from '../../../utils/permissions'
import { stateOf } from '../../../utils/status'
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

const PERMISSIONS = Object.keys(PARTNER_PERMISSIONS)

/** The boxes of a partner, for a new one and for one that is there. */
function PartnerFields({ partner }: { partner?: Partner }) {
  return (
    <>
      <Field label="Partner Name" required>
        {(control) => <input {...control} name="name" className="input" defaultValue={partner?.name} required maxLength={100} placeholder="e.g., Community XYZ" />}
      </Field>
      <fieldset>
        <legend className="block text-sm font-medium mb-1">Permissions</legend>
        {PERMISSIONS.map((permission) => (
          <label key={permission} className="w-fit flex items-center gap-2 text-sm cursor-pointer min-h-[32px] max-md:min-h-[44px]">
            <input type="checkbox" name={permission} defaultChecked={partner ? partner.permissions.includes(permission) : permission === 'catalog:read'} />
            {PARTNER_PERMISSIONS[permission]}
          </label>
        ))}
      </fieldset>
      <Field label="Requests per Minute" required hint="How many requests their program can send per minute.">
        {(control) => <input {...control} name="rate_limit" type="number" className="input" defaultValue={partner?.rate_limit_per_minute ?? 60} min={1} max={10000} required />}
      </Field>
      {/* With the limits of the API, which gives 20 to who has no other number */}
      <Field label="Unpaid Orders at Once" required hint="Each one opens a payment ticket in Discord, which has room for 50 in total.">
        {(control) => <input {...control} name="max_unpaid_orders" type="number" className="input" defaultValue={partner?.max_unpaid_orders ?? 20} min={1} max={500} required />}
      </Field>
    </>
  )
}
/** What its form says. */
const written = (form: FormData) => ({
  name: form.get('name') as string,
  permissions: PERMISSIONS.filter((permission) => form.get(permission) === 'on'),
  rate_limit_per_minute: Number(form.get('rate_limit')),
  max_unpaid_orders: Number(form.get('max_unpaid_orders')),
})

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
      toast.success('Partner created')
    },
    onError: (err: any) => toast.error('Failed to create the partner', { description: apiReason(err, 'Try again.') }),
  })

  const updateMutation = useMutation({
    mutationFn: ({ id, body }: { id: string; body: Record<string, unknown> }) =>
      api.put(`/admin/partners/${id}`, body),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-partners'] })
      setEditingPartner(null)
      toast.success('Partner updated')
    },
    onError: (err: any) => toast.error('Failed to update the partner', { description: apiReason(err, 'Try again.') }),
  })

  const revokeMutation = useMutation({
    mutationFn: (id: string) => api.delete(`/admin/partners/${id}`),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-partners'] })
      toast.success('Key revoked')
    },
    onError: (err: any) => toast.error('Failed to revoke the key', { description: apiReason(err, 'Try again.') }),
    onSettled: () => setRevokeTarget(null),
  })

  const handleCreate = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    createMutation.mutate(written(new FormData(e.currentTarget)))
  }

  const handleUpdate = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    if (!editingPartner) return
    const before = { ...editingPartner, permissions: PERMISSIONS.filter((one) => editingPartner.permissions.includes(one)) }
    // Only what changed: another admin can have saved the rest after this form was opened, and it would be put back
    const changed = Object.entries(written(new FormData(e.currentTarget))).filter(([field, value]) => String(value) !== String(before[field as keyof ReturnType<typeof written>]))
    updateMutation.mutate({ id: editingPartner.id, body: Object.fromEntries(changed) })
  }

  const columns: Column<Partner>[] = [
    {
      key: 'name', header: 'Name', sortable: true,
      render: (row) => (
        <div className="flex items-center gap-2">
          {row.is_active ? <ShieldCheck className="w-4 h-4 text-green-400" /> : <ShieldAlert className="w-4 h-4 text-gray-400" />}
          <span>{row.name}</span>
        </div>
      ),
    },
    {
      key: 'permissions', header: 'Permissions',
      render: (row) => (
        <div className="flex flex-wrap gap-1">
          {row.permissions.map((p) => (
            <span key={p} className="px-2 py-0.5 bg-blue-500/20 text-blue-400 text-xs rounded whitespace-nowrap">{PARTNER_PERMISSIONS[p] ?? p}</span>
          ))}
        </div>
      ),
      csvValue: (row) => row.permissions.map((p) => PARTNER_PERMISSIONS[p] ?? p).join(', '),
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
      render: (row) => <StatusBadge kind="partner" status={row.is_active ? 'active' : 'revoked'} />,
      csvValue: (row) => stateOf('partner', row.is_active ? 'active' : 'revoked').label,
    },
  ]

  return (
    <div className="space-y-4 sm:space-y-6">
      <PageHead main={<CreateButton onClick={() => { setShowCreate(true); setNewApiKey(null) }}>Create Partner</CreateButton>} />

      <div className="card p-4 sm:p-6">
        <DataTable<Partner>
          columns={columns}
          data={partners}
          isLoading={partnersQuery.isLoading}
          from={{ query: partnersQuery, what: 'the partners' }}
          searchPlaceholder="Search partners..."
          searchKeys={['name']}
          onRowClick={(row) => setEditingPartner(row)}
          emptyMessage="No partners yet"
          emptyDescription="A partner books orders from their own website, with a key that you give them."
          exportFilename="partners"
          actions={(row) => row.is_active ? (
            <button type="button" onClick={(e) => { e.stopPropagation(); setRevokeTarget(row) }} className="btn-danger text-sm px-3 py-1">Revoke</button>
          ) : null}
        />
      </div>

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
      <SlidePanel isOpen={showCreate} onClose={() => setShowCreate(false)} title="Create Partner">
        {newApiKey ? (
          <div className="space-y-4">
            <div className="bg-green-500/10 border border-green-500/30 rounded-lg p-4">
              <div className="text-sm text-green-400 font-semibold mb-2">Their Key</div>
              <div className="text-xs text-gray-400 mb-2">Copy it now: it is not shown again.</div>
              <div className="flex items-center gap-2 bg-black/50 rounded p-2">
                <code className="text-xs text-white flex-1 break-all">{newApiKey}</code>
                <button
                  type="button"
                  onClick={() => copy('Key', newApiKey)}
                  className="w-11 h-11 shrink-0 flex items-center justify-center rounded text-gray-400 hover:text-white hover:bg-wow-accent/50 transition-colors"
                  aria-label="Copy to clipboard"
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
            <PartnerFields />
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
            <PartnerFields partner={editingPartner} />

            <div className="pt-3 border-t border-gray-700 space-y-2">
              <DetailRow label="Created" value={formatLocalTime(editingPartner.created_at)} />
              <DetailRow label="Last Used" value={editingPartner.last_used_at ? formatLocalTime(editingPartner.last_used_at) : 'Never'} />
              <DetailRow label="Orders" value={String(editingPartner.order_count)} />
              {editingPartner.revoked_at && <DetailRow label="Revoked" value={formatLocalTime(editingPartner.revoked_at)} className="text-red-400" />}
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
