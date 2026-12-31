import { formatDate, formatGold, refunded } from '../utils/format'
import { formatLocalTime } from '../utils/orderTime'
import { useState, useEffect, useRef } from 'react'
import { keepPreviousData, useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Navigate, useSearchParams } from 'react-router'
import { toast } from 'sonner'
import { useAuth } from '../context/AuthContext'
import { operationsApi, ordersApi, Order } from '../services/api'
import { hasPermission } from '../services/api/auth'
import { ROUTES } from '../constants/routes'
import DisputeEvidence, { useDisputeDetail } from '../components/DisputeEvidence'
import EmptyState from '../components/EmptyState'
import { DiscordIcon } from '../components/JoinDiscord'
import { Loading } from '../components/InfinityLoader'
import { StillToChoose } from '../components/Choice'
import OrderNumber from '../components/OrderNumber'
import { SEO } from '../components/SEO'
import Field from '../components/ui/Field'
import Modal from '../components/ui/Modal'
import PreviousNext from '../components/ui/PreviousNext'
import { FailedQuery } from '../components/ui/QueryError'
import { pressed } from '../components/ui/RowCard'
import StatusBadge from '../components/ui/StatusBadge'
import { apiReason } from '../utils/apiError'
import { everyPage } from '../utils/everyPage'
import { DISPUTE_CATEGORIES, orderStatus, soldAs, stateOf } from '../utils/status'

const MAX_EVIDENCE_SIZE = 10 * 1024 * 1024 // 10 MB
const MAX_EVIDENCE_FILES = 20 // of a dispute, as in the API
const ALLOWED_EVIDENCE_TYPES = ['image/jpeg', 'image/png', 'image/gif', 'image/webp', 'application/pdf']

interface CustomerDispute {
  id: string
  order_id: string
  order_number: string
  service_name: string
  can_open: boolean  // the order: not everybody who reads the dispute opens its page
  category: string
  subject: string
  description: string
  status: string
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

/** What each category is for, next to its name in the form. */
const ABOUT: Record<string, string> = {
  service_quality: 'The boost was not done properly',
  wrong_service: 'A different service was delivered than ordered',
  communication: 'Booster was unresponsive or hard to reach',
  timing: 'Service took too long to complete',
  payment: 'Issues with payment or pricing',
  account_issue: 'Something happened to my account',
  behavior: 'Inappropriate behavior from booster',
  other: 'Other issue not listed above',
}
const categoryOf = ({ category }: CustomerDispute) => DISPUTE_CATEGORIES[category] ?? category

/** How it ended, and what came back with it: "Partial Refund: 10,000g". */
const endOf = (dispute: CustomerDispute) =>
  `${stateOf('resolution', dispute.resolution_type!).label}${dispute.refund_amount ? `: ${refunded(dispute)}` : ''}`

/** The API gives so many in a page. */
const PAGE_SIZE = 20

export default function DisputesPage() {
  const { user, isAuthenticated } = useAuth()
  const queryClient = useQueryClient()
  const [page, setPage] = useState(1)
  const [searchParams, setSearchParams] = useSearchParams()
  const [isCreating, setIsCreating] = useState(false)
  const [selectedOrderId, setSelectedOrderId] = useState<string>('')
  const [category, setCategory] = useState<string>('')
  const [subject, setSubject] = useState('')
  const [description, setDescription] = useState('')
  const [viewingId, setViewingId] = useState<string>()
  const [createFiles, setCreateFiles] = useState<File[]>([])
  const [uploadingEvidence, setUploadingEvidence] = useState(false)
  const top = useRef<HTMLHeadingElement>(null)  // another page is read from its beginning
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
  const disputesQuery = useQuery({
    queryKey: ['my-disputes', page],
    queryFn: () => operationsApi.getMyDisputes({ page }),
    placeholderData: keepPreviousData,
    enabled: isAuthenticated,
  })

  // All the orders that they bought (for creating disputes): a booster or an admin has more in the other lists
  const ordersQuery = useQuery({
    queryKey: ['my-orders', 'all'],
    queryFn: () => everyPage<Order>(100, (page) => ordersApi.list({ my_orders: true, page, page_size: 100 }).then(({ data }) => ({ rows: data.orders, total: data.total }))),
    enabled: isAuthenticated && isCreating,
  })

  // Create dispute mutation
  const createDisputeMutation = useMutation({
    mutationFn: (data: { order_id: string; category: string; subject: string; description: string }) =>
      operationsApi.createDispute(data),
    onSuccess: async (response) => {
      const disputeId = response?.data?.id
      // Upload attached files if any
      if (disputeId && createFiles.length > 0) {
        for (const file of createFiles) {
          try {
            await operationsApi.uploadDisputeEvidence(disputeId, file)
          } catch (error) {
            toast.error(`${file.name}: ${apiReason(error, 'Upload failed')}`)
          }
        }
      }
      for (const key of ['my-disputes', 'my-orders']) queryClient.invalidateQueries({ queryKey: [key] })  // its order says that it has one
      setIsCreating(false)
      setSelectedOrderId('')
      setCategory('')
      setSubject('')
      setDescription('')
      setCreateFiles([])
      toast.success(response?.data?.discord_channel_id
        ? 'Dispute opened'
        : 'Dispute opened. Its Discord ticket could not be opened, so an admin will write to you')
    },
  })
  const closeForm = () => {
    setIsCreating(false)
    if (createDisputeMutation.isError) createDisputeMutation.reset()  // what they wrote stays, and why it was not taken does not
  }

  // Fetch dispute detail when viewing. The list can be old, or without it: it is only for while this one comes
  const detailQuery = useDisputeDetail(viewingId)
  const disputeDetailData = detailQuery.data
  const disputes = (disputesQuery.data?.data?.disputes || []) as unknown as CustomerDispute[]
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

  // They paid it and it was not cancelled. To the one that has a dispute open they add what they have to say
  const eligibleOrders = (ordersQuery.data ?? []).filter((order: Order) =>
    order.status !== 'cancelled' && order.status !== 'pending' && !order.open_dispute_id
  )
  const hasNone = disputesQuery.isSuccess && disputes.length === 0
  // An older link can bring one that has a dispute since: the menu does not have it
  const isMissing = [!eligibleOrders.some(({ id }) => id === selectedOrderId) && 'Order', !category && 'Category', !subject.trim() && 'Subject', !description.trim() && 'Description']

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    if (isMissing.some(Boolean)) return

    createDisputeMutation.mutate({
      order_id: selectedOrderId,
      category,
      subject,
      description,
    })
  }

  // The channel of a dispute has one link for everybody in it: who settles it has another page
  if (linked && settlesThem) return <Navigate to={ROUTES.adminDispute(linked)} replace />

  return (
    <div className="max-w-6xl mx-auto px-4 py-8 sm:py-12">
      <SEO
        title="My Disputes"
        description="Manage your order disputes."
        keywords="disputes, orders"
        noIndex
      />
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 mb-6 sm:mb-8">
        <h1 ref={top} className="text-2xl sm:text-3xl font-bold scroll-mt-20">My Disputes</h1>
        {!hasNone && <button type="button" onClick={() => setIsCreating(true)} className="btn-primary w-full sm:w-auto">Open a Dispute</button>}
      </div>

      {disputesQuery.isLoading ? (
        <Loading>Loading your disputes...</Loading>
      ) : disputesQuery.isLoadingError ? (
        <FailedQuery query={disputesQuery} what="your disputes" />
      ) : hasNone ? (
        <EmptyState
          variant="generic" title="No Disputes Yet" description="If something went wrong with an order, open one."
          action={{ label: 'Open a Dispute', onClick: () => setIsCreating(true) }}
        />
      ) : (
        <>
          <ul className="space-y-4">
            {disputes.map((dispute) => (
              <li key={dispute.id} onClick={pressed(() => setViewingId(dispute.id))} className="card p-4 hover:bg-wow-accent/80 transition-colors cursor-pointer">
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1 mb-2 text-xs text-gray-400">
                  <StatusBadge kind="dispute" status={dispute.status} />
                  <span className="min-w-0 break-words"><OrderNumber number={dispute.order_number} opens={dispute.can_open} /> · {soldAs(dispute)}</span>
                </div>
                <button type="button" onClick={() => setViewingId(dispute.id)} className="font-semibold text-left max-w-full break-words hover:underline">{dispute.subject}</button>
                <p className="text-sm text-gray-400 mt-1 line-clamp-2 break-words">{dispute.description}</p>
                <div className="flex flex-wrap gap-x-4 mt-2 text-xs text-gray-400"><span>{categoryOf(dispute)}</span><span>{formatDate(dispute.created_at)}</span></div>
                {dispute.resolution_type && <p className="mt-3 pt-3 border-t border-gray-700 text-sm text-gray-300">{endOf(dispute)}</p>}
              </li>
            ))}
          </ul>
          <PreviousNext page={page} size={PAGE_SIZE} total={disputesQuery.data?.data.total ?? 0} what="dispute" onPage={(next) => { setPage(next); top.current?.scrollIntoView({ block: 'start', behavior: 'instant' }) }} />
        </>
      )}

      <Modal isOpen={isCreating} onClose={closeForm} title="Open a Dispute" width="lg">
        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <Field label="Order" required hint={ordersQuery.isSuccess && eligibleOrders.length === 0 && 'You have no order to open one about: it has to be paid, and without a dispute already.'}>
              {(control) => (
                <select {...control} value={selectedOrderId} onChange={(e) => setSelectedOrderId(e.target.value)} className="select">
                  <option value="">{ordersQuery.isLoading ? 'Loading your orders...' : 'Choose an order'}</option>
                  {eligibleOrders.map((order: Order) => (
                    <option key={order.id} value={order.id}>
                      {order.order_number} - {soldAs(order)} ({orderStatus(order.status, 'customer').label})
                    </option>
                  ))}
                </select>
              )}
            </Field>
            {ordersQuery.isLoadingError && <div className="mt-2"><FailedQuery query={ordersQuery} what="your orders" /></div>}
          </div>

          <Field label="Category" required>
            {(control) => (
              <select {...control} value={category} onChange={(e) => setCategory(e.target.value)} className="select">
                <option value="">Choose a category</option>
                {Object.entries(DISPUTE_CATEGORIES).map(([value, name]) => <option key={value} value={value}>{name} - {ABOUT[value]}</option>)}
              </select>
            )}
          </Field>
          <Field label="Subject" required>
            {(control) => (
              <input {...control} type="text" value={subject} onChange={(e) => setSubject(e.target.value)} placeholder="Brief summary of the issue" className="input" maxLength={200} />
            )}
          </Field>
          <Field label="Description" required>
            {(control) => (
              <textarea {...control} value={description} onChange={(e) => setDescription(e.target.value)} placeholder="What happened, and when" className="input h-32 resize-none" />
            )}
          </Field>

          <Field label="Evidence" optional hint={`Screenshots or PDFs, ${MAX_EVIDENCE_FILES} at most and up to 10 MB each`}>
            {(control) => (
              <>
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
                    if (createFiles.length + valid.length > MAX_EVIDENCE_FILES) toast.error(`A dispute takes ${MAX_EVIDENCE_FILES} files at most`)
                    setCreateFiles(prev => [...prev, ...valid].slice(0, MAX_EVIDENCE_FILES))
                    e.target.value = ''
                  }}
                />
                <button {...control} type="button" onClick={() => createFileInputRef.current?.click()} className="w-full min-h-[44px] border-2 border-dashed border-gray-600 rounded-lg px-4 py-3 text-sm text-gray-300 hover:border-gray-500 transition-colors">
                  Attach Files
                </button>
              </>
            )}
          </Field>
          {createFiles.length > 0 && (
            <ul className="space-y-1">
              {createFiles.map((f, i) => (
                <li key={i} className="flex items-center justify-between gap-2 text-sm bg-midnight-deep rounded px-3">
                  <span className="truncate">{f.name} ({(f.size / 1024 / 1024).toFixed(1)} MB)</span>
                  <button type="button" aria-label={`Remove ${f.name}`} onClick={() => setCreateFiles(prev => prev.filter((_, idx) => idx !== i))} className="min-h-[44px] text-red-400 hover:underline">
                    Remove
                  </button>
                </li>
              ))}
            </ul>
          )}

          <p className="text-sm text-gray-400">An admin reads it and answers you in its Discord ticket. You can add messages there, and you are told of each change.</p>
          <StillToChoose id="dispute-missing" names={isMissing} />
          {createDisputeMutation.isError && <p role="alert" className="text-sm text-red-400">{apiReason(createDisputeMutation.error, 'Failed to open the dispute. Please try again.')}</p>}
          <div className="flex gap-3 sm:justify-end">
            <button type="button" onClick={closeForm} className="btn-secondary max-sm:flex-1 max-sm:px-3">Cancel</button>
            <button type="submit" disabled={createDisputeMutation.isPending || isMissing.some(Boolean)} aria-describedby={isMissing.some(Boolean) ? 'dispute-missing' : undefined} className="btn-primary max-sm:flex-1 max-sm:px-3">
              {createDisputeMutation.isPending ? 'Opening...' : 'Submit Dispute'}
            </button>
          </div>
        </form>
      </Modal>

      <Modal isOpen={!!viewingId} onClose={() => setViewingId(undefined)} title={viewingDispute?.subject ?? 'Dispute'} width="xl">
        {!viewingDispute ? (detailQuery.isLoadingError ? <FailedQuery query={detailQuery} what="this dispute" /> : <Loading>Loading this dispute...</Loading>) : (
          <div className="space-y-4">
            <StatusBadge kind="dispute" status={viewingDispute.status} />
            <dl className="grid grid-cols-2 gap-4 text-sm [&_dt]:text-gray-400 [&_dd]:break-words">
              <div className="min-w-0">
                <dt>Order</dt>
                <dd><OrderNumber number={viewingDispute.order_number} opens={viewingDispute.can_open} /><span className="block text-gray-300">{soldAs(viewingDispute)}</span></dd>
              </div>
              <div className="min-w-0"><dt>Category</dt><dd>{categoryOf(viewingDispute)}</dd></div>
              <div className="min-w-0"><dt>Opened</dt><dd>{formatLocalTime(viewingDispute.created_at)}</dd></div>
              <div className="min-w-0"><dt>Last Updated</dt><dd>{formatLocalTime(viewingDispute.updated_at)}</dd></div>
            </dl>

            <div>
              <h3 className="text-sm text-gray-400 mb-2">Description</h3>
              <p className="bg-midnight-deep rounded-lg p-4 whitespace-pre-wrap break-words">{viewingDispute.description}</p>
            </div>

            {/* How its payment was when it was opened, and who did it. How the order goes is on its page, which its number opens */}
            {(() => {
              const ctx = (disputeDetailData?.data as any)?.context
              if (!ctx) return null
              return (
                <>
                  {ctx.payment_status?.total_gold != null && (
                    <p className="text-sm text-gray-300">Paid when it was opened: {formatGold(ctx.payment_status.gold_paid || 0)} of {formatGold(ctx.payment_status.total_gold)}</p>
                  )}
                  {ctx.reassignment_history?.length > 0 && (
                    <div>
                      <h3 className="text-sm text-gray-400 mb-2">Reassignment History</h3>
                      <div className="bg-midnight-deep rounded-lg p-3 space-y-2">
                        {ctx.reassignment_history.map((r: any, i: number) => (
                          <div key={i} className="text-sm">
                            <div className="text-xs text-gray-400">
                              {r.created_at ? formatLocalTime(r.created_at) : '—'}
                            </div>
                            {r.old_booster_name && (
                              <div className="text-gray-300">
                                {r.old_booster_name} → {r.new_booster_name}
                              </div>
                            )}
                            {r.reason && <div className="text-gray-400 text-xs">{r.reason}</div>}
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </>
              )
            })()}

            {/* Evidence */}
            <DisputeEvidence disputeId={viewingDispute.id}>
              {viewingDispute.status !== 'resolved' && viewingDispute.status !== 'closed' && (
                <button
                  type="button"
                  onClick={() => evidenceInputRef.current?.click()}
                  disabled={uploadingEvidence}
                  className="min-h-[44px] text-sm text-wow-gold hover:underline"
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

            {viewingDispute.resolution_type && (
              <div className="bg-green-500/10 border border-green-500/30 rounded-lg p-4 text-sm space-y-1 break-words">
                <h3 className="text-green-400 font-medium">How It Ended</h3>
                <p>{endOf(viewingDispute)}</p>
                {viewingDispute.resolution_notes && <p className="text-gray-300">{viewingDispute.resolution_notes}</p>}
                {viewingDispute.resolved_at && <p className="text-xs text-gray-400">{formatLocalTime(viewingDispute.resolved_at)}</p>}
              </div>
            )}

            {viewingDispute.discord_channel_id && viewingDispute.status !== 'resolved' && viewingDispute.status !== 'closed' && (
              <div className="bg-[#5865F2]/10 border border-[#5865F2]/30 rounded-lg p-4 flex items-center gap-3">
                <DiscordIcon className="w-6 h-6 shrink-0 text-[#5865F2]" />
                <div>
                  <h3 className="font-medium">Continue on Discord</h3>
                  <p className="text-sm text-gray-400">An admin answers you in its Discord ticket.</p>
                </div>
              </div>
            )}
          </div>
        )}
      </Modal>
    </div>
  )
}
