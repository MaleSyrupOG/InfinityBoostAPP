import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { adminApi } from '../../../services/api'

export default function WebhooksTab() {
  const queryClient = useQueryClient()
  const [isCreating, setIsCreating] = useState(false)
  const [editingWebhook, setEditingWebhook] = useState<any>(null)
  const [viewingDeliveries, setViewingDeliveries] = useState<string | null>(null)

  const { data: webhooksData, isLoading } = useQuery({
    queryKey: ['webhooks'],
    queryFn: () => adminApi.getWebhooks(),
  })

  const { data: eventTypesData } = useQuery({
    queryKey: ['webhook-event-types'],
    queryFn: () => adminApi.getWebhookEventTypes(),
  })

  const { data: deliveriesData } = useQuery({
    queryKey: ['webhook-deliveries', viewingDeliveries],
    queryFn: () => adminApi.getWebhookDeliveries(viewingDeliveries!, { limit: 20 }),
    enabled: !!viewingDeliveries,
  })

  const createMutation = useMutation({
    mutationFn: (data: any) => adminApi.createWebhook(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['webhooks'] })
      setIsCreating(false)
    },
  })

  const updateMutation = useMutation({
    mutationFn: ({ id, data }: { id: string; data: any }) => adminApi.updateWebhook(id, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['webhooks'] })
      setEditingWebhook(null)
    },
  })

  const deleteMutation = useMutation({
    mutationFn: (id: string) => adminApi.deleteWebhook(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['webhooks'] })
    },
  })

  const testMutation = useMutation({
    mutationFn: (id: string) => adminApi.testWebhook(id),
    onSuccess: (res) => {
      alert(res.data.success ? 'Test successful!' : `Test failed: ${res.data.error_message}`)
    },
  })

  const webhooks = webhooksData?.data || []
  const eventTypes = eventTypesData?.data?.event_types || []
  const deliveries = deliveriesData?.data?.deliveries || []

  const formatDate = (dateStr: string | null) => {
    if (!dateStr) return 'Never'
    return new Date(dateStr).toLocaleString()
  }

  return (
    <div className="space-y-4">
      <div className="card p-4 sm:p-6">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
          <h2 className="text-lg sm:text-xl font-bold">Webhooks</h2>
          <button onClick={() => setIsCreating(true)} className="btn-primary">
            + Create Webhook
          </button>
        </div>

        {isLoading ? (
          <div className="text-center py-8 text-gray-400">Loading webhooks...</div>
        ) : webhooks.length === 0 ? (
          <div className="text-center py-8 text-gray-400">
            No webhooks configured. Create one to receive real-time events.
          </div>
        ) : (
          <div className="space-y-3">
            {webhooks.map((webhook: any) => (
              <div key={webhook.id} className="bg-wow-accent/20 rounded-lg p-4">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="font-bold text-white">{webhook.name}</span>
                      <span className={`text-xs px-2 py-0.5 rounded ${webhook.is_active ? 'bg-green-500/20 text-green-400' : 'bg-red-500/20 text-red-400'}`}>
                        {webhook.is_active ? 'Active' : 'Inactive'}
                      </span>
                    </div>
                    <div className="text-sm text-gray-400 truncate max-w-md">{webhook.url}</div>
                    <div className="text-xs text-gray-500 mt-1">
                      Events: {webhook.events?.length || 0} | Last triggered: {formatDate(webhook.last_triggered_at)}
                      {webhook.failure_count > 0 && (
                        <span className="text-red-400 ml-2">({webhook.failure_count} failures)</span>
                      )}
                    </div>
                  </div>
                  <div className="flex gap-2">
                    <button
                      onClick={() => setViewingDeliveries(webhook.id)}
                      className="btn-secondary text-xs px-2 py-1"
                    >
                      Logs
                    </button>
                    <button
                      onClick={() => testMutation.mutate(webhook.id)}
                      disabled={testMutation.isPending}
                      className="btn-secondary text-xs px-2 py-1"
                    >
                      Test
                    </button>
                    <button
                      onClick={() => setEditingWebhook(webhook)}
                      className="btn-secondary text-xs px-2 py-1"
                    >
                      Edit
                    </button>
                    <button
                      onClick={() => {
                        if (confirm('Delete this webhook?')) {
                          deleteMutation.mutate(webhook.id)
                        }
                      }}
                      className="bg-red-600 hover:bg-red-700 text-white text-xs px-2 py-1 rounded"
                    >
                      Delete
                    </button>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Create/Edit Webhook Modal */}
      {(isCreating || editingWebhook) && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
          <div className="bg-wow-card rounded-lg p-6 max-w-lg w-full max-h-[90vh] overflow-y-auto">
            <h2 className="text-xl font-bold mb-4">
              {editingWebhook ? 'Edit Webhook' : 'Create Webhook'}
            </h2>
            <form
              onSubmit={(e) => {
                e.preventDefault()
                const form = e.target as HTMLFormElement
                const formData = new FormData(form)
                const selectedEvents = eventTypes
                  .filter((et: any) => formData.get(`event_${et.value}`) === 'on')
                  .map((et: any) => et.value)

                const data = {
                  name: formData.get('name') as string,
                  url: formData.get('url') as string,
                  events: selectedEvents,
                  secret: formData.get('secret') as string || undefined,
                  description: formData.get('description') as string || undefined,
                  is_active: formData.get('is_active') === 'on',
                }

                if (editingWebhook) {
                  updateMutation.mutate({ id: editingWebhook.id, data })
                } else {
                  createMutation.mutate(data)
                }
              }}
              className="space-y-4"
            >
              <div>
                <label className="block text-sm mb-1">Name</label>
                <input
                  type="text"
                  name="name"
                  className="input"
                  defaultValue={editingWebhook?.name}
                  required
                />
              </div>
              <div>
                <label className="block text-sm mb-1">URL</label>
                <input
                  type="url"
                  name="url"
                  className="input"
                  defaultValue={editingWebhook?.url}
                  placeholder="https://example.com/webhook"
                  required
                />
              </div>
              <div>
                <label className="block text-sm mb-1">Secret (optional, for HMAC signature)</label>
                <input
                  type="text"
                  name="secret"
                  className="input"
                  placeholder="Leave blank to not change"
                />
              </div>
              <div>
                <label className="block text-sm mb-1">Description (optional)</label>
                <textarea
                  name="description"
                  className="input"
                  rows={2}
                  defaultValue={editingWebhook?.description}
                />
              </div>
              <div>
                <label className="block text-sm mb-2">Events to Subscribe</label>
                <div className="grid grid-cols-2 gap-2 max-h-48 overflow-y-auto">
                  {eventTypes.map((et: any) => (
                    <label key={et.value} className="flex items-center gap-2 text-sm">
                      <input
                        type="checkbox"
                        name={`event_${et.value}`}
                        defaultChecked={editingWebhook?.events?.includes(et.value)}
                      />
                      {et.label}
                    </label>
                  ))}
                </div>
              </div>
              {editingWebhook && (
                <div>
                  <label className="flex items-center gap-2 text-sm">
                    <input
                      type="checkbox"
                      name="is_active"
                      defaultChecked={editingWebhook.is_active}
                    />
                    Active
                  </label>
                </div>
              )}
              <div className="flex gap-3">
                <button
                  type="button"
                  onClick={() => { setIsCreating(false); setEditingWebhook(null) }}
                  className="btn-secondary flex-1"
                >
                  Cancel
                </button>
                <button type="submit" className="btn-primary flex-1">
                  {editingWebhook ? 'Save' : 'Create'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Deliveries Modal */}
      {viewingDeliveries && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
          <div className="bg-wow-card rounded-lg p-6 max-w-2xl w-full max-h-[90vh] overflow-y-auto">
            <div className="flex items-center justify-between mb-4">
              <h2 className="text-xl font-bold">Delivery Logs</h2>
              <button onClick={() => setViewingDeliveries(null)} className="text-gray-400 hover:text-white">&#x2715;</button>
            </div>
            {deliveries.length === 0 ? (
              <div className="text-center py-8 text-gray-400">No deliveries yet</div>
            ) : (
              <div className="space-y-2">
                {deliveries.map((d: any) => (
                  <div key={d.id} className="bg-wow-accent/20 rounded p-3 text-sm">
                    <div className="flex items-center justify-between">
                      <span className="font-medium">{d.event_type}</span>
                      <span className={`px-2 py-0.5 rounded text-xs ${
                        d.status === 'success' ? 'bg-green-500/20 text-green-400' :
                        d.status === 'failed' ? 'bg-red-500/20 text-red-400' :
                        'bg-yellow-500/20 text-yellow-400'
                      }`}>
                        {d.status} {d.response_status && `(${d.response_status})`}
                      </span>
                    </div>
                    <div className="text-gray-400 text-xs mt-1">
                      {formatDate(d.created_at)} | Attempts: {d.attempt_count}
                    </div>
                    {d.error_message && (
                      <div className="text-red-400 text-xs mt-1">{d.error_message}</div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
