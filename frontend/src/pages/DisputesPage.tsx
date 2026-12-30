import { formatDate, formatGold, refunded } from '../utils/format'
import { formatLocalTime } from '../utils/orderTime'
import { useState, useEffect, useRef } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Navigate, useSearchParams } from 'react-router'
import { toast } from 'sonner'
import { useAuth } from '../context/AuthContext'
import { operationsApi, ordersApi, Order } from '../services/api'
import { hasPermission } from '../services/api/auth'
import { ROUTES } from '../constants/routes'
import DisputeEvidence, { useDisputeDetail } from '../components/DisputeEvidence'
import OrderNumber from '../components/OrderNumber'
import { SEO } from '../components/SEO'
import { FailedQuery } from '../components/ui/QueryError'
import StatusBadge from '../components/ui/StatusBadge'
import { apiReason } from '../utils/apiError'
import { BOOST_STEPS } from '../utils/boostSteps'
import { customerStatus, orderStatus, soldAs } from '../utils/status'

const MAX_EVIDENCE_SIZE = 10 * 1024 * 1024 // 10 MB
const ALLOWED_EVIDENCE_TYPES = ['image/jpeg', 'image/png', 'image/gif', 'image/webp', 'application/pdf']

interface CustomerDispute {
  id: string
  order_id: string
  order_number: string
  can_open: boolean  // the order: not everybody who reads the dispute opens its page
  category: string
  subject: string
  description: string
  status: string
  priority: number
  resolution_type: string | null
  resolution_notes: string | null
  refund_amount: number | null
  refund_balance?: number | null
  discord_channel_id: string | null
  created_at: string
  updated_at: string
  resolved_at: string | null
}

/** A dispute that is read alone says how it ended in another way than the list. */
const asInTheList = ({ resolution, ...one }: any): CustomerDispute => ({
  ...one, resolution_type: resolution?.type ?? null, resolution_notes: resolution?.notes ?? null, refund_amount: resolution?.refund_amount ?? null,
  refund_balance: resolution?.refund_balance ?? null, resolved_at: resolution?.resolved_at ?? null,
})

const DISPUTE_CATEGORIES = [
  { value: 'service_quality', label: 'Service Quality', description: 'The boost was not done properly' },
  { value: 'wrong_service', label: 'Wrong Service', description: 'A different service was delivered than ordered' },
  { value: 'communication', label: 'Communication', description: 'Booster was unresponsive or hard to reach' },
  { value: 'timing', label: 'Timing', description: 'Service took too long to complete' },
  { value: 'payment', label: 'Payment', description: 'Issues with payment or pricing' },
  { value: 'account_issue', label: 'Account Issue', description: 'Something happened to my account' },
  { value: 'behavior', label: 'Behavior', description: 'Inappropriate behavior from booster' },
  { value: 'other', label: 'Other', description: 'Other issue not listed above' },
]

/** The history of an order keeps its statuses and the stages of the boost. With a total of 0g, nobody had to pay it. */
const nameOfChange = (type: string, value: string, total_gold: number) => (
  BOOST_STEPS.find((step) => type === 'step' && step.value === value)?.label ?? customerStatus({ status: value, total_gold }).label
)

const PRIORITY_LABELS: Record<number, { color: string; label: string }> = {
  1: { color: 'text-blue-400', label: 'Low' },
  2: { color: 'text-orange-400', label: 'Medium' },
  3: { color: 'text-red-400', label: 'High' },
}

export default function DisputesPage() {
  const { user, isAuthenticated, isUnread } = useAuth()
  const queryClient = useQueryClient()
  const [searchParams, setSearchParams] = useSearchParams()
  const [isCreating, setIsCreating] = useState(false)
  const [selectedOrderId, setSelectedOrderId] = useState<string>('')
  const [category, setCategory] = useState<string>('')
  const [subject, setSubject] = useState('')
  const [description, setDescription] = useState('')
  const [priority, setPriority] = useState<number>(1)
  const [viewingId, setViewingId] = useState<string>()
  const [createFiles, setCreateFiles] = useState<File[]>([])
  const [uploadingEvidence, setUploadingEvidence] = useState(false)
  const evidenceInputRef = useRef<HTMLInputElement>(null)
  const createFileInputRef = useRef<HTMLInputElement>(null)

  // Check for order query param to auto-open create modal
  useEffect(() => {
    const orderParam = searchParams.get('order')
    if (orderParam) {
      setSelectedOrderId(orderParam)
      setIsCreating(true)
      // Clear the param from URL
      setSearchParams({})
    }
  }, [searchParams, setSearchParams])

  // Fetch user's disputes
  const { data: disputesData, isLoading } = useQuery({
    queryKey: ['my-disputes'],
    queryFn: () => operationsApi.getMyDisputes(),
    enabled: isAuthenticated,
  })

  // Fetch user's orders (for creating disputes)
  const { data: ordersData } = useQuery({
    queryKey: ['my-orders'],
    queryFn: () => ordersApi.list(),
    enabled: isAuthenticated && isCreating,
  })

  // Create dispute mutation
  const createDisputeMutation = useMutation({
    mutationFn: (data: { order_id: string; category: string; subject: string; description: string; priority: number }) =>
      operationsApi.createDispute(data),
    onSuccess: async (response) => {
      const disputeId = response?.data?.id
      // Upload attached files if any
      if (disputeId && createFiles.length > 0) {
        for (const file of createFiles) {
          try {
            await operationsApi.uploadDisputeEvidence(disputeId, file)
          } catch {
            toast.error(`Failed to upload ${file.name}`)
          }
        }
      }
      queryClient.invalidateQueries({ queryKey: ['my-disputes'] })
      setIsCreating(false)
      setSelectedOrderId('')
      setCategory('')
      setSubject('')
      setDescription('')
      setPriority(1)
      setCreateFiles([])
      toast.success(response?.data?.discord_channel_id
        ? 'Dispute created'
        : 'Dispute created. Its Discord ticket could not be opened, so an admin will write to you')
    },
    onError: (error) => toast.error(apiReason(error, 'Failed to create dispute')),
  })

  // Fetch dispute detail when viewing. The list can be old, or without it: it is only for while this one comes
  const detailQuery = useDisputeDetail(viewingId)
  const disputeDetailData = detailQuery.data
  const disputes = (disputesData?.data?.disputes || []) as unknown as CustomerDispute[]
  const viewingDispute = disputeDetailData ? asInTheList(disputeDetailData.data) : disputes.find(({ id }) => id === viewingId)

  // Evidence upload mutation
  const uploadEvidenceMutation = useMutation({
    mutationFn: async ({ disputeId, file, description }: { disputeId: string; file: File; description?: string }) => {
      return operationsApi.uploadDisputeEvidence(disputeId, file, description)
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['dispute-detail', viewingId] })
      toast.success('Evidence uploaded')
    },
    onError: (error) => toast.error(apiReason(error, 'Upload failed')),
  })

  const handleEvidenceUpload = async (files: FileList | null, disputeId: string) => {
    if (!files || files.length === 0) return
    setUploadingEvidence(true)
    for (const file of Array.from(files)) {
      if (file.size > MAX_EVIDENCE_SIZE) {
        toast.error(`${file.name} exceeds 10 MB limit`)
        continue
      }
      // Allow empty MIME (backend validates via magic bytes)
      if (file.type && !ALLOWED_EVIDENCE_TYPES.includes(file.type)) {
        toast.error(`${file.name}: unsupported file type`)
        continue
      }
      try {
        await uploadEvidenceMutation.mutateAsync({ disputeId, file })
      } catch {
        // onError handler already shows toast; continue to next file
      }
    }
    setUploadingEvidence(false)
    if (evidenceInputRef.current) evidenceInputRef.current.value = ''
  }

  const validateCreateFile = (file: File): string | null => {
    if (file.size > MAX_EVIDENCE_SIZE) return `${file.name} exceeds 10 MB limit`
    // Allow empty MIME — backend validates via magic bytes
    if (file.type && !ALLOWED_EVIDENCE_TYPES.includes(file.type)) return `${file.name}: unsupported file type`
    return null
  }

  // A notice, or Discord, has the address of one. Who settles them has another page (below)
  const linked = searchParams.get('dispute')
  const settlesThem = hasPermission(user, 'MANAGE_ORDERS')
  useEffect(() => {
    if (!linked || !isAuthenticated || settlesThem) return
    setViewingId(linked)
    setSearchParams({}, { replace: true })
    // It is about a change, and this page can be open since before
    for (const queryKey of [['my-disputes'], ['dispute-detail', linked]]) queryClient.invalidateQueries({ queryKey })
  }, [linked, isAuthenticated, settlesThem, setSearchParams, queryClient])
  const orders = ordersData?.data?.orders || []

  // Filter orders that can have disputes (not already disputed, not cancelled)
  const eligibleOrders = orders.filter((order: Order) =>
    order.status !== 'cancelled' && order.status !== 'pending'
  )

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    if (!selectedOrderId || !category || !subject || !description) return

    createDisputeMutation.mutate({
      order_id: selectedOrderId,
      category,
      subject,
      description,
      priority,
    })
  }

  // The channel of a dispute has one link for everybody in it: who settles it has another page
  if (linked && settlesThem) return <Navigate to={ROUTES.adminDispute(linked)} replace />

  if (isUnread) return null  // the website says it over the page
  if (!isAuthenticated) {
    return (
      <div className="min-h-screen flex items-center justify-center">
        <div className="text-center">
          <h1 className="text-2xl font-bold mb-4">Please Log In</h1>
          <p className="text-gray-400">You need to be logged in to view your disputes.</p>
        </div>
      </div>
    )
  }

  return (
    <div className="max-w-6xl mx-auto px-4 py-8">
      <SEO
        title="Disputes"
        description="Manage your order disputes."
        keywords="disputes, orders"
        noIndex
      />
      {/* Header */}
      <div className="flex justify-between items-center mb-8">
        <div>
          <h1 className="text-3xl font-bold">My Disputes</h1>
          <p className="text-gray-400 mt-1">View and manage your order disputes</p>
        </div>
        <button
          onClick={() => setIsCreating(true)}
          className="btn-primary"
        >
          Open New Dispute
        </button>
      </div>

      {/* Stats */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-8">
        <div className="card p-4 text-center">
          <div className="text-2xl font-bold">{disputes.length}</div>
          <div className="text-sm text-gray-400">Total Disputes</div>
        </div>
        <div className="card p-4 text-center">
          <div className="text-2xl font-bold text-yellow-400">
            {disputes.filter((d: CustomerDispute) => d.status === 'open' || d.status === 'under_review').length}
          </div>
          <div className="text-sm text-gray-400">Active</div>
        </div>
        <div className="card p-4 text-center">
          <div className="text-2xl font-bold text-green-400">
            {disputes.filter((d: CustomerDispute) => d.status === 'resolved').length}
          </div>
          <div className="text-sm text-gray-400">Resolved</div>
        </div>
        <div className="card p-4 text-center">
          <div className="text-2xl font-bold text-purple-400">
            {disputes.filter((d: CustomerDispute) => d.status === 'awaiting_response').length}
          </div>
          <div className="text-sm text-gray-400">Awaiting Response</div>
        </div>
      </div>

      {/* Disputes List */}
      {isLoading ? (
        <div className="text-center py-12 text-gray-400">Loading disputes...</div>
      ) : disputes.length === 0 ? (
        <div className="card p-12 text-center">
          <div className="text-6xl mb-4">🎫</div>
          <h2 className="text-xl font-bold mb-2">No Disputes</h2>
          <p className="text-gray-400 mb-6">
            You haven't opened any disputes yet. If you have an issue with an order,
            click the button above to create one.
          </p>
          <button
            onClick={() => setIsCreating(true)}
            className="btn-primary"
          >
            Open Your First Dispute
          </button>
        </div>
      ) : (
        <div className="space-y-4">
          {disputes.map((dispute: CustomerDispute) => (
            <div
              key={dispute.id}
              className="card p-4 hover:bg-wow-accent/80 transition-colors cursor-pointer"
              onClick={() => setViewingId(dispute.id)}
            >
              <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
                <div className="flex-1">
                  <div className="flex items-center gap-3 mb-2">
                    <StatusBadge kind="dispute" status={dispute.status} />
                    <span className={`text-xs ${PRIORITY_LABELS[dispute.priority]?.color}`}>
                      {PRIORITY_LABELS[dispute.priority]?.label} Priority
                    </span>
                    <span className="text-xs text-gray-500">Order: <OrderNumber number={dispute.order_number} opens={dispute.can_open} /></span>
                  </div>
                  <h3 className="font-semibold">{dispute.subject}</h3>
                  <p className="text-sm text-gray-400 mt-1 line-clamp-2">{dispute.description}</p>
                </div>
                <div className="text-right">
                  <div className="text-sm text-gray-400">
                    {formatDate(dispute.created_at)}
                  </div>
                  <div className="text-xs text-gray-500 mt-1">
                    {dispute.category.replace('_', ' ').toUpperCase()}
                  </div>
                </div>
              </div>
              {dispute.resolution_type && (
                <div className="mt-3 pt-3 border-t border-gray-700">
                  <div className="text-sm text-green-400">
                    Resolved: {dispute.resolution_type.replace('_', ' ')}
                    {!!dispute.refund_amount && ` (${refunded(dispute)} refunded)`}
                  </div>
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      {/* Create Dispute Modal */}
      {isCreating && (
        <div className="fixed inset-0 bg-black/70 flex items-center justify-center z-50 p-4">
          <div className="card p-6 max-w-lg w-full max-h-[90vh] overflow-y-auto">
            <div className="flex justify-between items-center mb-6">
              <h2 className="text-xl font-bold">Open a Dispute</h2>
              <button onClick={() => setIsCreating(false)} className="text-gray-400 hover:text-white">
                <svg className="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
                </svg>
              </button>
            </div>

            <form onSubmit={handleSubmit} className="space-y-4">
              {/* Order Selection */}
              <div>
                <label className="block text-sm font-medium mb-2">Select Order *</label>
                <select
                  value={selectedOrderId}
                  onChange={(e) => setSelectedOrderId(e.target.value)}
                  className="input w-full"
                  required
                >
                  <option value="">Select an order...</option>
                  {eligibleOrders.map((order: Order) => (
                    <option key={order.id} value={order.id}>
                      {order.order_number} - {soldAs(order)} ({orderStatus(order.status, 'customer').label})
                    </option>
                  ))}
                </select>
                {eligibleOrders.length === 0 && (
                  <p className="text-sm text-gray-400 mt-1">
                    No eligible orders found. Orders must be confirmed or completed to dispute.
                  </p>
                )}
              </div>

              {/* Category */}
              <div>
                <label className="block text-sm font-medium mb-2">Category *</label>
                <select
                  value={category}
                  onChange={(e) => setCategory(e.target.value)}
                  className="input w-full"
                  required
                >
                  <option value="">Select a category...</option>
                  {DISPUTE_CATEGORIES.map((cat) => (
                    <option key={cat.value} value={cat.value}>
                      {cat.label} - {cat.description}
                    </option>
                  ))}
                </select>
              </div>

              {/* Priority */}
              <div>
                <label className="block text-sm font-medium mb-2">Priority</label>
                <div className="flex gap-4">
                  {[1, 2, 3].map((p) => (
                    <label key={p} className="flex items-center gap-2 cursor-pointer">
                      <input
                        type="radio"
                        name="priority"
                        value={p}
                        checked={priority === p}
                        onChange={() => setPriority(p)}
                        className="form-radio"
                      />
                      <span className={PRIORITY_LABELS[p]?.color}>
                        {PRIORITY_LABELS[p]?.label}
                      </span>
                    </label>
                  ))}
                </div>
              </div>

              {/* Subject */}
              <div>
                <label className="block text-sm font-medium mb-2">Subject *</label>
                <input
                  type="text"
                  value={subject}
                  onChange={(e) => setSubject(e.target.value)}
                  placeholder="Brief summary of the issue"
                  className="input w-full"
                  maxLength={200}
                  required
                />
              </div>

              {/* Description */}
              <div>
                <label className="block text-sm font-medium mb-2">Description *</label>
                <textarea
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  placeholder="Please describe your issue in detail. Include any relevant information that might help us resolve this quickly."
                  className="input w-full h-32 resize-none"
                  required
                />
              </div>

              {/* Evidence Attachments */}
              <div>
                <label className="block text-sm font-medium mb-2">Evidence (optional)</label>
                <div
                  className="border-2 border-dashed border-gray-600 rounded-lg p-4 text-center cursor-pointer hover:border-gray-500 transition-colors"
                  onClick={() => createFileInputRef.current?.click()}
                >
                  <input
                    ref={createFileInputRef}
                    type="file"
                    multiple
                    accept="image/*,.pdf"
                    className="hidden"
                    onChange={(e) => {
                      const files = Array.from(e.target.files || [])
                      const valid: File[] = []
                      for (const f of files) {
                        const err = validateCreateFile(f)
                        if (err) { toast.error(err) } else { valid.push(f) }
                      }
                      setCreateFiles(prev => [...prev, ...valid])
                      e.target.value = ''
                    }}
                  />
                  <p className="text-gray-400 text-sm">Click to attach screenshots or PDFs (max 10 MB each)</p>
                </div>
                {createFiles.length > 0 && (
                  <div className="mt-2 space-y-1">
                    {createFiles.map((f, i) => (
                      <div key={i} className="flex items-center justify-between text-sm bg-midnight-deep rounded px-3 py-1.5">
                        <span className="truncate">{f.name} ({(f.size / 1024 / 1024).toFixed(1)} MB)</span>
                        <button
                          type="button"
                          onClick={() => setCreateFiles(prev => prev.filter((_, idx) => idx !== i))}
                          className="text-red-400 hover:text-red-300 ml-2"
                        >
                          Remove
                        </button>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* Info Box */}
              <div className="bg-blue-500/10 border border-blue-500/30 rounded-lg p-4 text-sm">
                <div className="flex items-start gap-3">
                  <span className="text-blue-400">ℹ️</span>
                  <div>
                    <p className="text-blue-400 font-medium mb-1">What happens next?</p>
                    <ul className="text-gray-400 space-y-1">
                      <li>• A Discord ticket will be created for your dispute</li>
                      <li>• An admin will review your case within 24 hours</li>
                      <li>• You can add evidence and messages in the Discord channel</li>
                      <li>• You'll be notified when there are updates</li>
                    </ul>
                  </div>
                </div>
              </div>

              <div className="flex justify-end gap-3 pt-4">
                <button
                  type="button"
                  onClick={() => setIsCreating(false)}
                  className="btn-secondary"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={createDisputeMutation.isPending || !selectedOrderId || !category || !subject || !description}
                  className="btn-primary"
                >
                  {createDisputeMutation.isPending ? 'Creating...' : 'Submit Dispute'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* View Dispute Modal */}
      {viewingId && !viewingDispute && (
        <div className="fixed inset-0 bg-black/70 flex items-center justify-center z-50 p-4">
          <div className="card p-6 max-w-2xl w-full">
            {detailQuery.isLoadingError
              ? <FailedQuery query={detailQuery} what="this dispute" />
              : <p className="text-center text-gray-400">Loading…</p>}
            <div className="flex justify-end mt-6">
              <button onClick={() => setViewingId(undefined)} className="btn-secondary">
                Close
              </button>
            </div>
          </div>
        </div>
      )}
      {viewingDispute && (
        <div className="fixed inset-0 bg-black/70 flex items-center justify-center z-50 p-4">
          <div className="card p-6 max-w-2xl w-full max-h-[90vh] overflow-y-auto">
            <div className="flex justify-between items-start mb-6">
              <div>
                <div className="flex items-center gap-3 mb-2">
                  <StatusBadge kind="dispute" status={viewingDispute.status} />
                  <span className={`text-xs ${PRIORITY_LABELS[viewingDispute.priority]?.color}`}>
                    {PRIORITY_LABELS[viewingDispute.priority]?.label} Priority
                  </span>
                </div>
                <h2 className="text-xl font-bold">{viewingDispute.subject}</h2>
              </div>
              <button onClick={() => setViewingId(undefined)} className="text-gray-400 hover:text-white">
                <svg className="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
                </svg>
              </button>
            </div>

            <div className="space-y-4">
              {/* Details */}
              <div className="grid grid-cols-2 gap-4">
                <div>
                  <div className="text-sm text-gray-400">Order</div>
                  <OrderNumber number={viewingDispute.order_number} opens={viewingDispute.can_open} />
                </div>
                <div>
                  <div className="text-sm text-gray-400">Category</div>
                  <div className="font-medium">{viewingDispute.category.replace('_', ' ')}</div>
                </div>
                <div>
                  <div className="text-sm text-gray-400">Created</div>
                  <div className="font-medium">
                    {formatLocalTime(viewingDispute.created_at)}
                  </div>
                </div>
                <div>
                  <div className="text-sm text-gray-400">Last Updated</div>
                  <div className="font-medium">
                    {formatLocalTime(viewingDispute.updated_at)}
                  </div>
                </div>
              </div>

              {/* Description */}
              <div>
                <div className="text-sm text-gray-400 mb-2">Description</div>
                <div className="bg-midnight-deep rounded-lg p-4 whitespace-pre-wrap">
                  {viewingDispute.description}
                </div>
              </div>

              {/* Context Snapshot */}
              {(() => {
                const ctx = (disputeDetailData?.data as any)?.context
                if (!ctx) return null
                const total = ctx.payment_status?.total_gold
                return (
                  <div className="space-y-3">
                    {/* Order Timeline */}
                    {ctx.timeline && ctx.timeline.length > 0 && (
                      <div>
                        <div className="text-sm text-gray-400 mb-2">Order Timeline</div>
                        <div className="bg-midnight-deep rounded-lg p-3 space-y-2">
                          {ctx.timeline.map((t: any, i: number) => (
                            <div key={i} className="flex items-center gap-3 text-sm">
                              <div className="text-xs text-gray-500 w-28 flex-shrink-0">
                                {t.created_at ? formatLocalTime(t.created_at) : '—'}
                              </div>
                              <div className="w-2 h-2 rounded-full bg-blue-400 flex-shrink-0" />
                              <div>
                                <span className="text-gray-300">{t.from_value ? nameOfChange(t.type, t.from_value, total) : '—'}</span>
                                <span className="text-gray-500 mx-1">→</span>
                                <span className="text-white font-medium">{nameOfChange(t.type, t.to_value, total)}</span>
                                {t.actor_type && (
                                  <span className="text-gray-500 ml-2 text-xs">by {t.actor_type}</span>
                                )}
                              </div>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}

                    {/* SLA Breaches */}
                    {ctx.sla_breaches && ctx.sla_breaches.length > 0 && (
                      <div>
                        <div className="text-sm text-gray-400 mb-2">SLA Records</div>
                        <div className="bg-midnight-deep rounded-lg p-3 space-y-2">
                          {ctx.sla_breaches.map((b: any, i: number) => (
                            <div key={i} className="flex items-center justify-between text-sm">
                              <div>
                                <StatusBadge kind="sla" status={String(b.status).toLowerCase()} />
                                <span className="text-gray-300 ml-2">{b.breach_type}</span>
                              </div>
                              {b.time_over_minutes != null && (
                                <span className="text-red-400 text-xs">{b.time_over_minutes} min over</span>
                              )}
                            </div>
                          ))}
                        </div>
                      </div>
                    )}

                    {/* Payment Status */}
                    {ctx.payment_status && ctx.payment_status.total_gold != null && (
                      <div>
                        <div className="text-sm text-gray-400 mb-2">Payment Status</div>
                        <div className="bg-midnight-deep rounded-lg p-3">
                          <div className="flex items-center justify-between text-sm mb-1">
                            <span className="text-gray-300">
                              {formatGold((ctx.payment_status.gold_paid || 0))} / {formatGold(ctx.payment_status.total_gold)}
                            </span>
                            <span className={ctx.payment_status.is_paid ? 'text-green-400' : 'text-yellow-400'}>
                              {ctx.payment_status.is_paid ? 'Paid' : 'Pending'}
                            </span>
                          </div>
                          <div className="w-full bg-gray-700 rounded-full h-1.5">
                            <div
                              className={`h-1.5 rounded-full ${ctx.payment_status.is_paid ? 'bg-green-500' : 'bg-yellow-500'}`}
                              style={{ width: `${ctx.payment_status.total_gold > 0 ? Math.min(100, ((ctx.payment_status.gold_paid || 0) / ctx.payment_status.total_gold) * 100) : 0}%` }}
                            />
                          </div>
                        </div>
                      </div>
                    )}

                    {/* Reassignment History */}
                    {ctx.reassignment_history && ctx.reassignment_history.length > 0 && (
                      <div>
                        <div className="text-sm text-gray-400 mb-2">Reassignment History</div>
                        <div className="bg-midnight-deep rounded-lg p-3 space-y-2">
                          {ctx.reassignment_history.map((r: any, i: number) => (
                            <div key={i} className="text-sm">
                              <div className="text-xs text-gray-500">
                                {r.created_at ? formatLocalTime(r.created_at) : '—'}
                              </div>
                              {r.old_booster_name && (
                                <div className="text-gray-300">
                                  {r.old_booster_name} → {r.new_booster_name}
                                </div>
                              )}
                              {r.reason && <div className="text-gray-500 text-xs">{r.reason}</div>}
                            </div>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                )
              })()}

              {/* Evidence */}
              <DisputeEvidence disputeId={viewingDispute.id}>
                {viewingDispute.status !== 'resolved' && viewingDispute.status !== 'closed' && (
                  <button
                    type="button"
                    onClick={() => evidenceInputRef.current?.click()}
                    disabled={uploadingEvidence}
                    className="text-sm text-blue-400 hover:text-blue-300"
                  >
                    {uploadingEvidence ? 'Uploading...' : '+ Add Evidence'}
                  </button>
                )}
                <input
                  ref={evidenceInputRef}
                  type="file"
                  multiple
                  accept="image/*,.pdf"
                  className="hidden"
                  onChange={(e) => handleEvidenceUpload(e.target.files, viewingDispute.id)}
                />
              </DisputeEvidence>

              {/* Resolution (if resolved) */}
              {viewingDispute.resolution_type && (
                <div className="bg-green-500/10 border border-green-500/30 rounded-lg p-4">
                  <div className="text-green-400 font-medium mb-2">Resolution</div>
                  <div className="text-sm">
                    <div className="mb-1">
                      <span className="text-gray-400">Type:</span>{' '}
                      {viewingDispute.resolution_type.replace('_', ' ')}
                    </div>
                    {!!viewingDispute.refund_amount && (
                      <div className="mb-1">
                        <span className="text-gray-400">Refund:</span>{' '}
                        {refunded(viewingDispute)}
                      </div>
                    )}
                    {viewingDispute.resolution_notes && (
                      <div>
                        <span className="text-gray-400">Notes:</span>{' '}
                        {viewingDispute.resolution_notes}
                      </div>
                    )}
                    {viewingDispute.resolved_at && (
                      <div className="mt-2 text-xs text-gray-500">
                        Resolved on {formatLocalTime(viewingDispute.resolved_at)}
                      </div>
                    )}
                  </div>
                </div>
              )}

              {/* Discord Link */}
              {viewingDispute.discord_channel_id && viewingDispute.status !== 'resolved' && viewingDispute.status !== 'closed' && (
                <div className="bg-[#5865F2]/10 border border-[#5865F2]/30 rounded-lg p-4">
                  <div className="flex items-center gap-3">
                    <svg className="w-6 h-6 text-[#5865F2]" viewBox="0 0 24 24" fill="currentColor">
                      <path d="M20.317 4.3698a19.7913 19.7913 0 00-4.8851-1.5152.0741.0741 0 00-.0785.0371c-.211.3753-.4447.8648-.6083 1.2495-1.8447-.2762-3.68-.2762-5.4868 0-.1636-.3933-.4058-.8742-.6177-1.2495a.077.077 0 00-.0785-.037 19.7363 19.7363 0 00-4.8852 1.515.0699.0699 0 00-.0321.0277C.5334 9.0458-.319 13.5799.0992 18.0578a.0824.0824 0 00.0312.0561c2.0528 1.5076 4.0413 2.4228 5.9929 3.0294a.0777.0777 0 00.0842-.0276c.4616-.6304.8731-1.2952 1.226-1.9942a.076.076 0 00-.0416-.1057c-.6528-.2476-1.2743-.5495-1.8722-.8923a.077.077 0 01-.0076-.1277c.1258-.0943.2517-.1923.3718-.2914a.0743.0743 0 01.0776-.0105c3.9278 1.7933 8.18 1.7933 12.0614 0a.0739.0739 0 01.0785.0095c.1202.099.246.1981.3728.2924a.077.077 0 01-.0066.1276 12.2986 12.2986 0 01-1.873.8914.0766.0766 0 00-.0407.1067c.3604.698.7719 1.3628 1.225 1.9932a.076.076 0 00.0842.0286c1.961-.6067 3.9495-1.5219 6.0023-3.0294a.077.077 0 00.0313-.0552c.5004-5.177-.8382-9.6739-3.5485-13.6604a.061.061 0 00-.0312-.0286zM8.02 15.3312c-1.1825 0-2.1569-1.0857-2.1569-2.419 0-1.3332.9555-2.4189 2.157-2.4189 1.2108 0 2.1757 1.0952 2.1568 2.419 0 1.3332-.9555 2.4189-2.1569 2.4189zm7.9748 0c-1.1825 0-2.1569-1.0857-2.1569-2.419 0-1.3332.9554-2.4189 2.1569-2.4189 1.2108 0 2.1757 1.0952 2.1568 2.419 0 1.3332-.946 2.4189-2.1568 2.4189Z"/>
                    </svg>
                    <div>
                      <div className="font-medium text-[#5865F2]">Continue on Discord</div>
                      <p className="text-sm text-gray-400">
                        A ticket has been created for this dispute. Check Discord to communicate with our support team.
                      </p>
                    </div>
                  </div>
                </div>
              )}
            </div>

            <div className="flex justify-end mt-6">
              <button onClick={() => setViewingId(undefined)} className="btn-secondary">
                Close
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
