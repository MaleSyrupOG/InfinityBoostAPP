import PageTitle from '../../../components/PageTitle'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useSearchParams } from 'react-router'
import { operationsApi, Dispute } from '../../../services/api'
import { hasPermission } from '../../../services/api/auth'
import { ROUTES } from '../../../constants/routes'
import { useAuth } from '../../../context/AuthContext'
import { QUERY_KEYS } from '../../../constants/queryKeys'
import { DataTable, type Column, OnlySome, SlidePanel, useToast } from '../../../components/admin/shared'
import { GAME_ROLE_LABELS } from '../../../utils/wow-constants'
import OrderLink from '../../../components/admin/OrderLink'
import DisputeEvidence, { useDisputeDetail } from '../../../components/DisputeEvidence'
import { FailedQuery } from '../../../components/ui/QueryError'
import StatusBadge from '../../../components/ui/StatusBadge'
import { DISPUTE_STATES, stateOf } from '../../../utils/status'
import { apiReason } from '../../../utils/apiError'
import { formatGold, formatPercent, refunded } from '../../../utils/format'
import { formatLocalTime } from '../../../utils/orderTime'
import { ANOTHER_ADMIN_WRITES } from '../../../utils/permissions'

const TEAM_STATES = { leader: 'Leader', member: null, former: 'Former member' }

/** The page of one says who is in it in another way than the list. */
function asInTheList(one: any): Dispute {
  return {
    ...one, customer_id: one.customer.id, customer_name: one.customer.name, booster_id: one.booster?.id ?? null, booster_name: one.booster?.name ?? null,
    resolution_type: one.resolution?.type ?? null, resolved_at: one.resolution?.resolved_at ?? null,
  }
}

/** What a full refund is, and what the admin has to do with it. How a seat gives it back is said before this, if it is not cancelled. */
function whatGoesBack(order: string | null, { gold, balance, is_cancelled }: NonNullable<Dispute['gives_back']>, run: Dispute['run']): string {
  if (!gold && !balance) return `Nothing is left to give back of ${order}.`
  const parts = [gold && `${formatGold(gold)} of gold`, balance && `${formatGold(balance)} of balance`].filter(Boolean).join(' and ')
  return [
    `A full refund of ${order} is ${gold && balance ? `${formatGold(gold + balance)}: ` : ''}${parts}.`,
    gold && balance && 'A part of it is gold first.',
    balance && (!run || run.is_closed) && 'The balance is of the customer again at once.',
    gold && (is_cancelled ? 'The order is cancelled, so its gold goes back with Return gold in the order, and the customer confirms it with a code.'
      : !run && 'Give the gold in the game, and write it down in the order as a refund.'),
  ].filter(Boolean).join(' ')
}

export default function DisputesTab() {
  const queryClient = useQueryClient()
  const { addToast } = useToast()
  const { user } = useAuth()
  // The one that is open is in the address, a notice and Discord open it, and so is the filter: Command Center opens the ones to settle
  const [searchParams, setSearchParams] = useSearchParams()
  const openId = searchParams.get('dispute') ?? undefined, statusFilter = searchParams.get('status') ?? ''
  const address = (status: string, dispute?: string) => ({ ...(status && { status }), ...(dispute && { dispute }) })
  const close = () => setSearchParams(address(statusFilter), { replace: true })

  const disputesQuery = useQuery({
    queryKey: QUERY_KEYS.disputes(statusFilter),
    queryFn: () => operationsApi.getDisputes({ status: statusFilter || undefined, limit: 100 }),
    refetchInterval: 60_000,  // as the number of the menu
  })
  const disputes: Dispute[] = disputesQuery.data?.data?.disputes || []

  const { data: disputeStatsData } = useQuery({
    queryKey: QUERY_KEYS.disputeStats,
    queryFn: () => operationsApi.getDisputeStats(),
  })

  // The list can be without it, for its filter, or say how it was before another admin settled it: it is only for while this one comes
  const detailQuery = useDisputeDetail(openId)
  const detail = detailQuery.data?.data
  const dispute: Dispute | undefined = detail ? asInTheList(detail) : disputes.find(({ id }) => id === openId)
  // A warning goes to one account, even if a team did the order
  const whoIsWarned = dispute?.team && dispute.booster_name ? ` (${dispute.booster_name})` : ''
  const isOver = !!dispute && ['resolved', 'closed'].includes(dispute.status)

  function refresh() {
    // The order says the gold that a dispute gave back
    for (const queryKey of [QUERY_KEYS.disputes(), QUERY_KEYS.disputeStats, ['dispute-detail', openId], ['order', dispute?.order_id]]) queryClient.invalidateQueries({ queryKey })
  }

  const updateDisputeStatusMutation = useMutation({
    mutationFn: ({ disputeId, data }: { disputeId: string; data: { status: string; assigned_to?: string } }) =>
      operationsApi.updateDisputeStatus(disputeId, data),
    onSuccess: () => {
      refresh()
      addToast({ type: 'success', title: 'Dispute status updated' })
    },
    onError: (err: any) => {
      refresh()  // another admin may have settled it meanwhile
      addToast({ type: 'error', title: 'Failed to update dispute', message: apiReason(err, err.message) })
    },
  })

  const resolveDisputeMutation = useMutation({
    // `warned`: with the dispute that is answered. Another one can be open when the answer comes
    mutationFn: ({ disputeId, data }: {
      disputeId: string; data: { resolution_type: string; resolution_notes: string; refund_amount?: number }; warned: { id: string; name: string | null } | null
    }) => operationsApi.resolveDispute(disputeId, data),
    onSuccess: (_answer, { warned }) => {
      refresh()
      close()
      addToast({
        type: 'success', title: 'Dispute resolved',
        ...(warned && {
          message: `${warned.name} got a warning, and can still take orders. ${hasPermission(user, 'MANAGE_USERS') ? 'To stop them, ban them in Users.' : 'An admin who manages the users can ban them.'}`,
          ...(hasPermission(user, 'MANAGE_USERS') && { link: { to: ROUTES.adminUser(warned.id), text: `Open ${warned.name} in Users` } }),
        }),
      })
    },
    onError: (err: any) => {
      refresh()  // as above
      addToast({ type: 'error', title: 'Failed to resolve dispute', message: apiReason(err, err.message) })
    },
  })

  const columns: Column<Dispute>[] = [
    {
      key: 'order_number',
      header: 'Order',
      sortable: true,
      render: (dispute) => (dispute.order_number ? <OrderLink number={dispute.order_number} id={dispute.order_id} /> : <span>-</span>),
    },
    {
      key: 'customer_name',
      header: 'Customer',
      sortable: true,
      render: (dispute) => <span>{dispute.customer_name || 'Unknown'}</span>,
    },
    {
      key: 'category',
      header: 'Category',
      sortable: true,
      render: (dispute) => <span className="capitalize">{dispute.category.replace('_', ' ')}</span>,
    },
    {
      key: 'subject',
      header: 'Subject',
      render: (dispute) => (
        <span className="max-w-[200px] truncate block">{dispute.subject}</span>
      ),
    },
    {
      key: 'status',
      header: 'Status',
      sortable: true,
      render: (dispute) => (
        <StatusBadge kind="dispute" status={dispute.status} />
      ),
    },
  ]

  return (
    <>
      <div className="card p-6">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
          <PageTitle />
          <select
            value={statusFilter}
            onChange={(e) => setSearchParams(address(e.target.value), { replace: true })}
            aria-label="Status of the disputes"
            className="select text-sm w-full sm:w-48"
          >
            <option value="">All Statuses</option>
            <option value="unresolved">Not settled yet</option>
            {DISPUTE_STATES.map((status) => (
              <option key={status} value={status}>{stateOf('dispute', status).label}</option>
            ))}
          </select>
        </div>

        {/* Dispute Stats */}
        {disputeStatsData?.data && (
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
            <div className="bg-midnight-deep rounded-lg p-4 text-center">
              <div className="text-2xl font-bold text-blue-400">{disputeStatsData.data.total}</div>
              <div className="text-xs text-gray-400">Total Disputes</div>
            </div>
            <div className="bg-midnight-deep rounded-lg p-4 text-center">
              <div className="text-2xl font-bold text-yellow-400">{disputeStatsData.data.open}</div>
              <div className="text-xs text-gray-400">Open</div>
            </div>
            <div className="bg-midnight-deep rounded-lg p-4 text-center">
              <div className="text-2xl font-bold text-green-400">{disputeStatsData.data.resolved}</div>
              <div className="text-xs text-gray-400">Resolved</div>
            </div>
            <div className="bg-midnight-deep rounded-lg p-4 text-center">
              <div className="text-2xl font-bold text-wow-gold">{disputeStatsData.data.resolution_rate === null ? '—' : formatPercent(disputeStatsData.data.resolution_rate)}</div>
              <div className="text-xs text-gray-400">Resolution Rate</div>
            </div>
          </div>
        )}

        {/* Disputes Table */}
        <DataTable
          columns={columns}
          data={disputes}
          isLoading={disputesQuery.isLoading}
          from={{ query: disputesQuery, what: 'the disputes' }}
          searchPlaceholder="Search disputes..."
          searchKeys={['order_number' as keyof Dispute, 'customer_name' as keyof Dispute, 'subject' as keyof Dispute]}
          onRowClick={({ id }) => setSearchParams(address(statusFilter, id))}
          emptyMessage="No disputes found"
          isFiltered={!!statusFilter}
        />
        <OnlySome shown={disputes.length} total={disputesQuery.data?.data?.total} isFirst />
      </div>

      {/* Dispute Detail SlidePanel */}
      <SlidePanel
        isOpen={!!openId}
        onClose={close}
        title={dispute?.subject || 'Dispute'}
        width="lg"
      >
        {!dispute && (detailQuery.isLoadingError
          ? <FailedQuery query={detailQuery} what="this dispute" />
          : <p className="text-gray-400">Loading…</p>)}
        {dispute && (
          <div className="space-y-4">
            <p className="text-sm text-gray-400">Order: <OrderLink number={dispute.order_number || dispute.order_id} id={dispute.order_id} /></p>

            <div className="grid grid-cols-2 gap-4 text-sm [&>*]:min-w-0 break-words">
              <div>
                <span className="text-gray-400">Customer:</span>
                <span className="ml-2">{dispute.customer_name || 'Unknown'}</span>
              </div>
              {!dispute.team && (
                <div>
                  <span className="text-gray-400">Booster:</span>
                  <span className="ml-2">{dispute.booster_name || 'N/A'}</span>
                </div>
              )}
              <div>
                <span className="text-gray-400">Category:</span>
                <span className="ml-2 capitalize">{dispute.category.replace('_', ' ')}</span>
              </div>
              <div>
                <span className="text-gray-400">Status:</span>
                <span className="ml-2">{stateOf('dispute', dispute.status).label}</span>
              </div>
              <div className="col-span-2">
                <span className="text-gray-400">Created:</span>
                <span className="ml-2">{formatLocalTime(dispute.created_at)}</span>
              </div>
              {dispute.opened_by && (
                <div className="col-span-2">
                  <span className="text-gray-400">Opened by:</span>
                  <span className="ml-2">{dispute.opened_by.name}, for the customer</span>
                </div>
              )}
            </div>

            {dispute.team && (
              <div className="text-sm break-words">
                <h4 id="dispute-team" className="text-gray-400 mb-1">Team</h4>
                <ul aria-labelledby="dispute-team" className="space-y-1">
                  {dispute.team.map((member) => (
                    <li key={member.booster_id} className={member.state === 'former' ? 'text-gray-500' : undefined}>
                      {[
                        member.name, TEAM_STATES[member.state], member.plays && GAME_ROLE_LABELS[member.plays],
                      ].filter(Boolean).join(' · ')}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {detail && (
              <div className="text-sm">
                <h4 className="text-gray-400 mb-1">Description</h4>
                <p className="bg-midnight-deep rounded-lg p-3 whitespace-pre-wrap break-words">{detail.description}</p>
              </div>
            )}

            <DisputeEvidence disputeId={dispute.id} />

            {!isOver && (
              <div className="border-t border-gray-700 pt-4 mt-4">
                <h4 className="font-bold mb-3">Quick Actions</h4>
                <div className="flex flex-wrap gap-2 mb-4">
                  <button
                    onClick={() => updateDisputeStatusMutation.mutate({ disputeId: dispute.id, data: { status: 'under_review' } })}
                    className="px-3 py-1 bg-blue-500/20 text-blue-400 rounded text-sm hover:bg-blue-500/30"
                  >
                    Mark Under Review
                  </button>
                  <button
                    onClick={() => updateDisputeStatusMutation.mutate({ disputeId: dispute.id, data: { status: 'escalated' } })}
                    className="px-3 py-1 bg-red-500/20 text-red-400 rounded text-sm hover:bg-red-500/30"
                  >
                    Escalate
                  </button>
                </div>

                <h4 className="font-bold mb-3">Resolve Dispute</h4>
                {dispute.run && (
                  <p className="mb-3 text-sm text-gray-300">
                    It is a seat of {dispute.run.name}{dispute.gives_back?.is_cancelled ? '.' : `, which costs ${formatGold(dispute.run.price)} with its balance. A refund is given back ${dispute.run.is_closed
                      ? 'now: the gold opens Return gold in its order, and the platform pays it. The boosters keep their share.' : 'when an admin closes the run: it fills the line of this seat.'}`}
                  </p>
                )}
                {dispute.gives_back && (
                  <p className="mb-3 text-sm text-gray-300">{whatGoesBack(dispute.order_number, dispute.gives_back, dispute.run)}</p>
                )}
                {dispute.is_about_them ? (
                  <p className="text-sm text-gray-400">You did this order, or led it, so another admin solves its dispute.</p>
                ) : <form onSubmit={(e) => {
                  e.preventDefault()
                  const formData = new FormData(e.currentTarget), answer = formData.get('resolution_type') as string
                  resolveDisputeMutation.mutate({
                    disputeId: dispute.id,
                    warned: answer === 'booster_warning' && dispute.booster_id ? { id: dispute.booster_id, name: dispute.booster_name } : null,
                    data: {
                      resolution_type: answer,
                      resolution_notes: formData.get('resolution_notes') as string,
                      refund_amount: formData.get('refund_amount') ? parseInt(formData.get('refund_amount') as string) : undefined,
                    }
                  })
                }}>
                  <div className="space-y-3">
                    <div>
                      <label className="block text-sm text-gray-400 mb-1">Resolution Type</label>
                      <select name="resolution_type" required className="select w-full">
                        <option value="">Select resolution...</option>
                        {!dispute.is_own && <option value="full_refund">Full Refund</option>}
                        {!dispute.is_own && <option value="partial_refund">Partial Refund</option>}
                        <option value="redo_service">Redo Service</option>
                        <option value="booster_warning">Booster Warning{whoIsWarned}</option>
                        <option value="no_action">No Action Needed</option>
                      </select>
                    </div>
                    {dispute.is_own ? <p className="text-sm text-gray-400">{ANOTHER_ADMIN_WRITES}</p> : (
                      <div>
                        <label className="block text-sm text-gray-400 mb-1">Refund Amount (if applicable)</label>
                        <input type="number" name="refund_amount" placeholder="Gold amount" min={0} className="input w-full" />
                      </div>
                    )}
                    <div>
                      <label className="block text-sm text-gray-400 mb-1">Resolution Notes (min 10 characters)</label>
                      <textarea name="resolution_notes" required minLength={10} rows={3} className="input w-full" placeholder="Describe the resolution in detail..." />
                    </div>
                  </div>
                  <div className="flex justify-end gap-3 mt-4">
                    <button type="button" onClick={close} className="btn-secondary">
                      Close
                    </button>
                    <button type="submit" className="btn-primary" disabled={resolveDisputeMutation.isPending}>
                      {resolveDisputeMutation.isPending ? 'Resolving...' : 'Resolve Dispute'}
                    </button>
                  </div>
                </form>}
              </div>
            )}

            {dispute.status === 'resolved' && dispute.resolution_type && (
              <div className="border-t border-gray-700 pt-4 mt-4">
                <h4 className="font-bold mb-2 text-green-400">Resolved</h4>
                <p className="text-sm"><span className="text-gray-400">Type:</span> {dispute.resolution_type.replace('_', ' ')}</p>
                {!!detail?.resolution?.refund_amount && (
                  <p className="text-sm"><span className="text-gray-400">Refund:</span> {refunded(detail.resolution)}</p>
                )}
                {detail?.resolution?.notes && (
                  <p className="text-sm whitespace-pre-wrap break-words"><span className="text-gray-400">Notes:</span> {detail.resolution.notes}</p>
                )}
                {dispute.resolved_at && (
                  <p className="text-sm"><span className="text-gray-400">Resolved:</span> {formatLocalTime(dispute.resolved_at)}</p>
                )}
              </div>
            )}
          </div>
        )}
      </SlidePanel>
    </>
  )
}
