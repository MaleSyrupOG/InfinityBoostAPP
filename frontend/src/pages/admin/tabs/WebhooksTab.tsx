import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { adminApi } from '../../../services/api'
import { SlidePanel, ConfirmAction, useToast } from '../../../components/admin/shared'
import { useAuth } from '../../../context/AuthContext'
import { FailedQuery } from '../../../components/ui/QueryError'
import { apiReason } from '../../../utils/apiError'

export default function WebhooksTab() {
  const queryClient = useQueryClient()
  const { addToast } = useToast()
  const { isAuthenticated, user } = useAuth()
  const [webhookPanel, setWebhookPanel] = useState<'create' | 'edit' | 'detail' | 'deliveries' | null>(null)
  const [selectedWebhook, setSelectedWebhook] = useState<any>(null)
  const [deleteTarget, setDeleteTarget] = useState<string | null>(null)

  const isAdmin = isAuthenticated && user?.role === 'admin'

  const webhooksQuery = useQuery({
    queryKey: ['webhooks'],
    queryFn: () => adminApi.getWebhooks(),
    enabled: isAdmin,
  })
  const { data: webhooksData, isLoading } = webhooksQuery

  const { data: eventTypesData } = useQuery({
    queryKey: ['webhook-event-types'],
    queryFn: () => adminApi.getWebhookEventTypes(),
    enabled: isAdmin,
  })

  const deliveriesQuery = useQuery({
    queryKey: ['webhook-deliveries', selectedWebhook?.id],
    queryFn: () => adminApi.getWebhookDeliveries(selectedWebhook!.id, { limit: 20 }),
    enabled: webhookPanel === 'deliveries' && !!selectedWebhook,
  })
  const deliveriesData = deliveriesQuery.data

  const createMutation = useMutation({
    mutationFn: (data: any) => adminApi.createWebhook(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['webhooks'] })
      setWebhookPanel(null)
      setSelectedWebhook(null)
      addToast({ type: 'success', title: 'Webhook created' })
    },
    onError: (err: any) => {
      addToast({ type: 'error', title: 'Failed to create webhook', message: apiReason(err, err.message) })
    },
  })

  const updateMutation = useMutation({
    mutationFn: ({ id, data }: { id: string; data: any }) => adminApi.updateWebhook(id, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['webhooks'] })
      setWebhookPanel(null)
      setSelectedWebhook(null)
      addToast({ type: 'success', title: 'Webhook updated' })
    },
    onError: (err: any) => {
      addToast({ type: 'error', title: 'Failed to update webhook', message: apiReason(err, err.message) })
    },
  })

  const deleteMutation = useMutation({
    mutationFn: (id: string) => adminApi.deleteWebhook(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['webhooks'] })
      setDeleteTarget(null)
      addToast({ type: 'success', title: 'Webhook deleted' })
    },
    onError: (err: any) => {
      addToast({ type: 'error', title: 'Failed to delete webhook', message: apiReason(err, err.message) })
    },
  })

  const testMutation = useMutation({
    mutationFn: (id: string) => adminApi.testWebhook(id),
    onSuccess: (res) => {
      addToast({
        type: res.data.success ? 'success' : 'error',
        title: res.data.success ? 'Test successful' : 'Test failed',
        message: res.data.success ? undefined : res.data.error_message,
      })
    },
    onError: (err: any) => {
      addToast({ type: 'error', title: 'Test request failed', message: apiReason(err, err.message) })
    },
  })

  const webhooks = webhooksData?.data || []
  const eventTypes = eventTypesData?.data?.event_types || []
  const deliveries = deliveriesData?.data?.deliveries || []

  const formatDate = (dateStr: string | null) => {
    if (!dateStr) return 'Never'
    return new Date(dateStr).toLocaleString('en-US')
  }

  const openDetail = (webhook: any) => {
    setSelectedWebhook(webhook)
    setWebhookPanel('detail')
  }

  const openEdit = (webhook: any) => {
    setSelectedWebhook(webhook)
    setWebhookPanel('edit')
  }

  const openDeliveries = (webhook: any) => {
    setSelectedWebhook(webhook)
    setWebhookPanel('deliveries')
  }

  const handleFormSubmit = (e: React.FormEvent<HTMLFormElement>) => {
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

    if (webhookPanel === 'edit' && selectedWebhook) {
      updateMutation.mutate({ id: selectedWebhook.id, data })
    } else {
      createMutation.mutate(data)
    }
  }

  const isFormPanel = webhookPanel === 'create' || webhookPanel === 'edit'

  return (
    <div className="space-y-4">
      <div className="card p-4 sm:p-6">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
          <h2 className="text-lg sm:text-xl font-bold">Webhooks</h2>
          <button
            onClick={() => {
              setSelectedWebhook(null)
              setWebhookPanel('create')
            }}
            className="btn-primary"
          >
            + Create Webhook
          </button>
        </div>

        {isLoading ? (
          <div className="space-y-3">
            {[...Array(3)].map((_, i) => (
              <div key={i} className="bg-wow-accent/20 rounded-lg p-4 animate-pulse">
                <div className="flex items-center gap-2 mb-2">
                  <div className="h-5 w-32 bg-wow-accent/50 rounded" />
                  <div className="h-4 w-14 bg-wow-accent/40 rounded" />
                </div>
                <div className="h-4 w-64 bg-wow-accent/30 rounded mb-1" />
                <div className="h-3 w-48 bg-wow-accent/20 rounded" />
              </div>
            ))}
          </div>
        ) : webhooksQuery.isLoadingError ? (
          <FailedQuery query={webhooksQuery} what="the webhooks" />
        ) : webhooks.length === 0 ? (
          <div className="text-center py-8 text-gray-400">
            No webhooks configured. Create one to receive real-time events.
          </div>
        ) : (
          <div className="space-y-3">
            {webhooks.map((webhook: any) => (
              <div
                key={webhook.id}
                className="bg-wow-accent/20 rounded-lg p-4 cursor-pointer hover:bg-wow-accent/30 transition-colors"
                onClick={() => openDetail(webhook)}
              >
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                  <div className="min-w-0">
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
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Create/Edit Webhook SlidePanel */}
      <SlidePanel
        isOpen={isFormPanel}
        onClose={() => { setWebhookPanel(null); setSelectedWebhook(null) }}
        title={webhookPanel === 'edit' ? 'Edit Webhook' : 'Create Webhook'}
        width="lg"
      >
        <form id="webhook-form" onSubmit={handleFormSubmit} className="space-y-4">
          <div>
            <label className="block text-sm mb-1">Name</label>
            <input
              type="text"
              name="name"
              className="input"
              defaultValue={selectedWebhook?.name}
              required
            />
          </div>
          <div>
            <label className="block text-sm mb-1">URL</label>
            <input
              type="url"
              name="url"
              className="input"
              defaultValue={selectedWebhook?.url}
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
              defaultValue={selectedWebhook?.description}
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
                    defaultChecked={selectedWebhook?.events?.includes(et.value)}
                  />
                  {et.label}
                </label>
              ))}
            </div>
          </div>
          {webhookPanel === 'edit' && selectedWebhook && (
            <div>
              <label className="flex items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  name="is_active"
                  defaultChecked={selectedWebhook.is_active}
                />
                Active
              </label>
            </div>
          )}
          <div className="flex gap-3">
            <button
              type="button"
              onClick={() => { setWebhookPanel(null); setSelectedWebhook(null) }}
              className="btn-secondary flex-1"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="btn-primary flex-1"
              disabled={createMutation.isPending || updateMutation.isPending}
            >
              {webhookPanel === 'edit' ? 'Save' : 'Create'}
            </button>
          </div>
        </form>
      </SlidePanel>

      {/* Webhook Detail SlidePanel */}
      <SlidePanel
        isOpen={webhookPanel === 'detail' && !!selectedWebhook}
        onClose={() => { setWebhookPanel(null); setSelectedWebhook(null) }}
        title={selectedWebhook?.name || 'Webhook Detail'}
        width="lg"
        footer={
          selectedWebhook && (
            <div className="flex flex-wrap gap-2">
              <button
                onClick={() => openEdit(selectedWebhook)}
                className="btn-secondary text-sm px-3 py-1.5"
              >
                Edit
              </button>
              <button
                onClick={() => testMutation.mutate(selectedWebhook.id)}
                disabled={testMutation.isPending}
                className="btn-secondary text-sm px-3 py-1.5"
              >
                {testMutation.isPending ? 'Testing...' : 'Test'}
              </button>
              <button
                onClick={() => openDeliveries(selectedWebhook)}
                className="btn-secondary text-sm px-3 py-1.5"
              >
                View Logs
              </button>
              <button
                onClick={() => setDeleteTarget(selectedWebhook.id)}
                className="bg-red-600 hover:bg-red-700 text-white text-sm px-3 py-1.5 rounded transition-colors"
              >
                Delete
              </button>
            </div>
          )
        }
      >
        {selectedWebhook && (
          <div className="space-y-4">
            <div className="flex items-center gap-2">
              <span className={`text-xs px-2 py-0.5 rounded ${selectedWebhook.is_active ? 'bg-green-500/20 text-green-400' : 'bg-red-500/20 text-red-400'}`}>
                {selectedWebhook.is_active ? 'Active' : 'Inactive'}
              </span>
            </div>

            <div>
              <div className="text-xs text-gray-500 uppercase mb-1">URL</div>
              <div className="text-sm text-gray-300 break-all bg-wow-accent/20 rounded p-2">{selectedWebhook.url}</div>
            </div>

            {selectedWebhook.description && (
              <div>
                <div className="text-xs text-gray-500 uppercase mb-1">Description</div>
                <div className="text-sm text-gray-300">{selectedWebhook.description}</div>
              </div>
            )}

            <div>
              <div className="text-xs text-gray-500 uppercase mb-1">Subscribed Events</div>
              <div className="flex flex-wrap gap-1.5">
                {(selectedWebhook.events || []).map((evt: string) => (
                  <span key={evt} className="text-xs bg-wow-accent/30 text-gray-300 px-2 py-0.5 rounded">
                    {evt}
                  </span>
                ))}
                {(!selectedWebhook.events || selectedWebhook.events.length === 0) && (
                  <span className="text-xs text-gray-500">No events subscribed</span>
                )}
              </div>
            </div>

            <div className="grid grid-cols-2 gap-4 text-sm">
              <div>
                <div className="text-xs text-gray-500 uppercase mb-1">Last Triggered</div>
                <div className="text-gray-300">{formatDate(selectedWebhook.last_triggered_at)}</div>
              </div>
              <div>
                <div className="text-xs text-gray-500 uppercase mb-1">Failures</div>
                <div className={selectedWebhook.failure_count > 0 ? 'text-red-400' : 'text-gray-300'}>
                  {selectedWebhook.failure_count || 0}
                </div>
              </div>
              <div>
                <div className="text-xs text-gray-500 uppercase mb-1">Created</div>
                <div className="text-gray-300">{formatDate(selectedWebhook.created_at)}</div>
              </div>
              <div>
                <div className="text-xs text-gray-500 uppercase mb-1">Secret</div>
                <div className="text-gray-300">{selectedWebhook.secret ? 'Configured' : 'None'}</div>
              </div>
            </div>
          </div>
        )}
      </SlidePanel>

      {/* Deliveries SlidePanel */}
      <SlidePanel
        isOpen={webhookPanel === 'deliveries' && !!selectedWebhook}
        onClose={() => { setWebhookPanel(null); setSelectedWebhook(null) }}
        title="Delivery Logs"
        width="lg"
      >
        {deliveriesQuery.isLoadingError ? (
          <FailedQuery query={deliveriesQuery} what="the deliveries" />
        ) : deliveries.length === 0 ? (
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
      </SlidePanel>

      {/* Delete Confirmation */}
      <ConfirmAction
        isOpen={!!deleteTarget}
        onCancel={() => setDeleteTarget(null)}
        onConfirm={() => {
          if (deleteTarget) deleteMutation.mutate(deleteTarget)
        }}
        title="Delete Webhook"
        message="This will permanently remove the webhook and all its delivery history. This action cannot be undone."
        confirmLabel="Delete"
        variant="danger"
        requireConfirmText="DELETE"
        isPending={deleteMutation.isPending}
      />
    </div>
  )
}
