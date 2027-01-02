import { useState } from 'react'
import PageHead from '../../../components/admin/PageHead'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Link, useSearchParams } from 'react-router'
import { operationsApi, Dispute } from '../../../services/api'
import { hasPermission } from '../../../services/api/auth'
import { ROUTES } from '../../../constants/routes'
import { useAuth } from '../../../context/AuthContext'
import { QUERY_KEYS } from '../../../constants/queryKeys'
import { ConfirmAction, DataTable, type Column, DetailRow, OnlySome, SlidePanel, useToast } from '../../../components/admin/shared'
import { GAME_ROLE_LABELS } from '../../../utils/wow-constants'
import AddFiles from '../../../components/admin/AddFiles'
import OrderLink from '../../../components/admin/OrderLink'
import DisputeEvidence, { useDisputeDetail } from '../../../components/DisputeEvidence'
import { StillToChoose } from '../../../components/Choice'
import Field from '../../../components/ui/Field'
import { FailedQuery } from '../../../components/ui/QueryError'
import StatCard, { StatCards } from '../../../components/ui/StatCard'
import StatusBadge from '../../../components/ui/StatusBadge'
import { DISPUTE_CATEGORIES, DISPUTE_STATES, stateOf } from '../../../utils/status'
import { apiReason } from '../../../utils/apiError'
import { sendEvidence } from '../../../utils/evidence'
import { counted, formatGold, formatPercent, refunded } from '../../../utils/format'
import { formatLocalTime } from '../../../utils/orderTime'

const TEAM_STATES = { leader: 'Leader', member: null, former: 'Former member' }

/** The page of one says who is in it in another way than the list. */
function asInTheList(one: any): Dispute {
  return {
    ...one, customer_id: one.customer.id, customer_name: one.customer.name, booster_id: one.booster?.id ?? null, booster_name: one.booster?.name ?? null,
    resolution_type: one.resolution?.type ?? null, resolved_at: one.resolution?.resolved_at ?? null,
  }
}

const categoryOf = ({ category }: Dispute) => DISPUTE_CATEGORIES[category] ?? category

/** What a full refund is, and what the admin has to do with it. How a seat gives it back is said before this, if it is not cancelled. */
function whatGoesBack({ order_number: order, run, with_advertiser: has }: Dispute, { gold, balance, is_cancelled, cancel_first, is_recorded, waits_for_payment }: NonNullable<Dispute['gives_back']>): string {
  const comesAfter = 'an admin with Manage Payments records its gold on its page, and it goes back with a refund code. Then solve the dispute.'
  if (has) {
    return `${order} is cancelled, and ${has.name} still has ${formatGold(has.gold)} of it. Once an admin with Manage Payments writes down that it was handed over, it goes back with a refund code${
      gold ? `, and the ${formatGold(gold)} that arrived with it.` : '. Then solve the dispute.'}`
  }
  if (is_cancelled && is_recorded === false) return `${order} is cancelled, and its gold is not written down. First ${comesAfter}`
  if (!gold && !balance) return waits_for_payment ? `${order} waits for its payment, and there is nothing to give back.` : `Nothing is left to give back of ${order}.`
  // Its balance pays a part of it while it is open
  if (cancel_first && waits_for_payment) return `${order} waits for its payment. To give back everything that has arrived, cancel it: ${formatGold(gold + balance)} goes back with that${gold ? `, ${formatGold(balance)} of it as balance` : ', as balance'}. Then solve the dispute.`
  // It would stay in the queue, and somebody would play it for nothing
  if (cancel_first && is_recorded === false) return `Nobody is doing ${order} now, and its gold is not written down. To give everything back, cancel it${balance ? `: its ${formatGold(balance)} of balance goes back with that` : ''}. After that, ${comesAfter}`
  if (cancel_first) return `Nobody is doing ${order} now. To give everything back, cancel it: ${formatGold(gold + balance)} goes back with that, and it leaves the queue. Then solve the dispute.`
  const parts = [gold && `${formatGold(gold)} of gold`, balance && `${formatGold(balance)} of balance`].filter(Boolean).join(' and ')
  const both = gold && balance ? formatGold(gold + balance) : ''
  return [
    waits_for_payment ? `${order} waits for its payment, so a full refund is only what has arrived: ${parts}.`
      : `A full refund of ${order} is ${both && `${both}: `}${parts}.`,
    gold && balance && 'A part of it is gold first.',
    balance && (!run || run.is_closed) && 'The balance is of the customer again at once.',
    gold && (is_cancelled ? 'The order is cancelled, so its gold goes back in Refund, on the page of the order, and the customer confirms it with a code.'
      : !run && (is_recorded === false
        ? 'Nobody has written down the gold of the order: once it is solved, an admin with Manage Payments records that first in Refunds to Send, and then gives this back.'
        : 'Give the gold in the game, and write it down in the order as a refund.')),
  ].filter(Boolean).join(' ')
}

/** What an admin does with a dispute that goes on, and the state that it has after it. */
const CHANGES = [{ to: 'under_review', name: 'Mark Under Review' }, { to: 'escalated', name: 'Escalate' }]

/** The answers of an admin, with the names that they have once it is over. */
const RESOLUTIONS = ['full_refund', 'partial_refund', 'redo_service', 'booster_warning', 'no_action']
const GIVES_BACK = ['full_refund', 'partial_refund']
const NOTES_AT_LEAST = 10  // as the API asks for them

interface Answer {
  type: string
  notes: string
  /** In gold. Without it, a full refund is all that is left. */
  refund?: number
}
const NO_ANSWER: Answer = { type: '', notes: '' }

/** What an admin reads before they answer, because nobody takes it back: how much goes to the customer, and who is told. */
function whatItDoes(dispute: Dispute, { type, refund }: Answer): string {
  const { gives_back: left, with_advertiser: has, run, booster_name: booster, opened_by: opener } = dispute, customer = dispute.customer_name || 'the customer'
  const all = left ? left.gold + left.balance : undefined
  const amount = refund ?? (type === 'full_refund' ? all : 0)
  // More than there is left is refused, with its reason
  const balance = left && amount && amount <= left.gold + left.balance ? Math.max(0, amount - left.gold) : 0
  // Of a cancelled order all of it goes back for that, now and whatever the answer is
  const goesBack = left?.is_cancelled ? `The order is cancelled, ${has
    ? `and ${has.name} still has ${left.gold ? `${formatGold(has.gold)} of it: once they hand it over, it goes back to ${customer} with the ${formatGold(left.gold)} that arrived` : 'its gold'}`
    : left.gold ? `so all of its gold, ${formatGold(left.gold)}, goes back to ${customer} in Refund, on the page of the order`
    : left.is_recorded === false ? 'and none of its gold goes back until an admin records it' : 'and nothing is left to give back'}`
    : amount === undefined ? `All that is left goes back to ${customer}`
    : !amount ? 'No gold goes back'
      : `${formatGold(amount)} goes back to ${customer}${run && !run.is_closed ? ` when ${run.name} is closed` : ''}`
        + (!balance ? '' : balance === amount ? ', as balance' : `: ${formatGold(amount - balance)} of gold and ${formatGold(balance)} of balance`)
  const isWarned = type === 'booster_warning' && !!booster
  const hear = [customer, !isWarned && booster, opener?.name].filter(Boolean), last = hear.pop()
  const told = `${isWarned ? `${booster} gets a warning, and ` : ''}${hear.length ? `${hear.join(', ')} and ${last} are told` : `${last} is told`}`
  return `The dispute about ${dispute.order_number} ends with “${stateOf('resolution', type).label}”. ${goesBack}. ${told[0].toUpperCase()}${told.slice(1)}. This cannot be undone.`
}

export default function DisputesTab() {
  const queryClient = useQueryClient()
  const { addToast } = useToast()
  const { user } = useAuth()
  // The one that is open is in the address, a notice and Discord open it, and so is the filter: Command Center opens the ones to settle
  const [searchParams, setSearchParams] = useSearchParams()
  const openId = searchParams.get('dispute') ?? undefined, statusFilter = searchParams.get('status') ?? ''
  const address = (status: string, dispute?: string) => ({ ...(status && { status }), ...(dispute && { dispute }) })
  const [answer, setAnswer] = useState<Answer>(NO_ANSWER)
  const [isAsking, setIsAsking] = useState(false)
  // What was written is about the one that was open
  const [answered, setAnswered] = useState(openId)
  if (answered !== openId) {
    setAnswered(openId)
    setAnswer(NO_ANSWER)
    setIsAsking(false)
  }
  const close = () => setSearchParams(address(statusFilter), { replace: true })

  const disputesQuery = useQuery({
    queryKey: QUERY_KEYS.disputes(statusFilter),
    queryFn: () => operationsApi.getDisputes({ status: statusFilter || undefined, limit: 100 }),
    refetchInterval: 60_000,  // as the number of the menu
  })
  const disputes: Dispute[] = disputesQuery.data?.data?.disputes || []

  const statsQuery = useQuery({
    queryKey: QUERY_KEYS.disputeStats,
    queryFn: () => operationsApi.getDisputeStats(),
  })
  const stats = statsQuery.data?.data

  // The list can be without it, for its filter, or say how it was before another admin settled it: it is only for while this one comes
  const detailQuery = useDisputeDetail(openId)
  const detail = detailQuery.data?.data
  const dispute: Dispute | undefined = detail ? asInTheList(detail) : disputes.find(({ id }) => id === openId)
  // A warning goes to one account, even if a team did the order
  const whoIsWarned = dispute?.team && dispute.booster_name ? ` (${dispute.booster_name})` : ''
  const isOver = !!dispute && ['resolved', 'closed'].includes(dispute.status)
  const cancelFirst = !!dispute?.gives_back?.cancel_first && dispute.gives_back.gold + dispute.gives_back.balance > 0
  // It is cancelled, and the gold that it gives back is not in it yet
  const waitsForGold = !!dispute?.gives_back?.is_cancelled && (dispute.gives_back.is_recorded === false || !!dispute.with_advertiser && !dispute.gives_back.gold)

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
    onSettled: () => setIsAsking(false),
    onError: (err: any) => {
      refresh()  // as above
      addToast({ type: 'error', title: 'Failed to resolve dispute', message: apiReason(err, err.message) })
    },
  })

  const addEvidenceMutation = useMutation({
    mutationFn: ({ disputeId, files }: { disputeId: string; files: File[] }) => (
      sendEvidence(disputeId, files, (name, why) => addToast({ type: 'error', title: `Failed to send ${name}`, message: why }))
    ),
    onSuccess: (sent) => {
      if (sent > 0) addToast({ type: 'success', title: `${counted(sent, 'file')} added` })
    },
    onSettled: (_sent, _error, { disputeId }) => queryClient.invalidateQueries({ queryKey: ['dispute-detail', disputeId] }),
  })

  // A part of it is as much as the admin says
  const isPart = answer.type === 'partial_refund'
  const missing = [!answer.type && 'Resolution', isPart && !answer.refund && 'Refund Amount', !answer.notes.trim() && 'Resolution Notes']

  const resolve = (one: Dispute) => resolveDisputeMutation.mutate({
    disputeId: one.id,
    warned: answer.type === 'booster_warning' && one.booster_id ? { id: one.booster_id, name: one.booster_name } : null,
    data: { resolution_type: answer.type, resolution_notes: answer.notes, refund_amount: answer.refund },
  })

  const columns: Column<Dispute>[] = [
    {
      key: 'order_number',
      header: 'Order',
      sortable: true,
      render: (dispute) => (dispute.order_number ? <OrderLink number={dispute.order_number} id={dispute.order_id} /> : <span>—</span>),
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
      render: (dispute) => <span>{categoryOf(dispute)}</span>,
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
      <div className="space-y-4 sm:space-y-6">
        <PageHead>
          <select
            value={statusFilter}
            onChange={(e) => setSearchParams(address(e.target.value), { replace: true })}
            aria-label="Status of the disputes"
            className="select text-sm w-full sm:w-48"
          >
            <option value="">All Statuses</option>
            <option value="unresolved">Not Settled</option>
            {DISPUTE_STATES.map((status) => (
              <option key={status} value={status}>{stateOf('dispute', status).label}</option>
            ))}
          </select>
        </PageHead>

        <div>
          {statsQuery.isLoadingError ? <FailedQuery query={statsQuery} what="the figures of the disputes" /> : (
            <StatCards className="lg:grid-cols-4">
              <StatCard label="Total Disputes" value={stats?.total} />
              <StatCard label="Not Settled" value={stats?.open} color={stats?.open ? 'text-yellow-400' : undefined} />
              <StatCard label="Resolved" value={stats?.resolved} color={stats?.resolved ? 'text-green-400' : undefined} />
              <StatCard
                label="Resolution Rate" note="of all the disputes"
                value={stats && stats.resolution_rate !== null ? formatPercent(stats.resolution_rate) : undefined}
              />
            </StatCards>
          )}
        </div>

        <div className="card p-4 sm:p-6">
          {/* Disputes Table */}
          <DataTable
            columns={columns}
            data={disputes}
            isLoading={disputesQuery.isLoading}
            from={{ query: disputesQuery, what: 'the disputes' }}
            searchPlaceholder="Search disputes..."
            searchKeys={['order_number' as keyof Dispute, 'customer_name' as keyof Dispute, 'subject' as keyof Dispute]}
            onRowClick={({ id }) => setSearchParams(address(statusFilter, id))}
            emptyMessage="No disputes yet"
            isFiltered={!!statusFilter}
            onClear={() => setSearchParams(address(''), { replace: true })}
          />
          <OnlySome shown={disputes.length} total={disputesQuery.data?.data?.total} isFirst />
        </div>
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
          : <p className="text-gray-400">Loading...</p>)}
        {dispute && (
          <div className="space-y-4">
            <div className="space-y-2">
              <DetailRow label="Order"><span className="text-sm"><OrderLink number={dispute.order_number || dispute.order_id} id={dispute.order_id} /></span></DetailRow>
              <DetailRow label="Customer" value={dispute.customer_name || 'Unknown'} />
              {!dispute.team && dispute.booster_name && <DetailRow label="Booster" value={dispute.booster_name} />}
              <DetailRow label="Category" value={categoryOf(dispute)} />
              <DetailRow label="Status"><StatusBadge kind="dispute" status={dispute.status} /></DetailRow>
              <DetailRow label="Created" value={formatLocalTime(dispute.created_at)} />
              {dispute.opened_by && <DetailRow label="Opened By" value={`${dispute.opened_by.name}, for the customer`} />}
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

            <DisputeEvidence disputeId={dispute.id}>
              {!isOver && (
                <AddFiles disabled={addEvidenceMutation.isPending} onChoose={(files) => addEvidenceMutation.mutate({ disputeId: dispute.id, files })}>
                  {addEvidenceMutation.isPending ? 'Sending...' : 'Add Evidence'}
                </AddFiles>
              )}
            </DisputeEvidence>

            {!isOver && (
              <div className="border-t border-gray-700 pt-4 mt-4 space-y-4">
                <div className="flex flex-wrap gap-2">
                  {CHANGES.filter(({ to }) => to !== dispute.status).map(({ to, name }) => (
                    <button
                      key={to} type="button" disabled={updateDisputeStatusMutation.isPending} className="btn-secondary text-sm"
                      onClick={() => updateDisputeStatusMutation.mutate({ disputeId: dispute.id, data: { status: to } })}
                    >
                      {name}
                    </button>
                  ))}
                </div>

                <div className="space-y-3">
                  <h3 className="font-bold">Resolve Dispute</h3>
                  {dispute.run && (
                    <p className="text-sm text-gray-300">
                      It is a seat of {dispute.run.name}{dispute.gives_back?.is_cancelled ? '.' : `, which costs ${formatGold(dispute.run.price)} with its balance. A refund is given back ${dispute.run.is_closed
                        ? 'now: its gold goes back in Refund, on the page of the order, and the platform pays it. The boosters keep their share.' : 'when an admin closes the run: it fills the line of this seat.'}`}
                    </p>
                  )}
                  {dispute.gives_back && (
                    <p className="text-sm text-gray-300">{whatGoesBack(dispute, dispute.gives_back)}</p>
                  )}
                  {dispute.with_advertiser && hasPermission(user, 'MANAGE_PAYMENTS') && <Link to={ROUTES.adminHandOvers} className="btn-secondary text-sm">Open Gold With Advertisers</Link>}
                  {cancelFirst && <Link to={ROUTES.adminOrderDetail(dispute.order_id)} className="btn-secondary text-sm">Open {dispute.order_number} to Cancel It</Link>}
                </div>
                {dispute.is_about_them ? (
                  <p className="text-sm text-gray-400">You did this order, or led it, so another admin solves its dispute.</p>
                ) : (
                  <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); setIsAsking(true) }}>
                    <Field label="Resolution" required>
                      {(control) => (
                        <select {...control} name="resolution_type" required className="select w-full" value={answer.type} onChange={(e) => setAnswer({ ...answer, type: e.target.value })}>
                          <option value="">Choose the resolution</option>
                          {RESOLUTIONS.filter((type) => !((dispute.another_writes || waitsForGold) && GIVES_BACK.includes(type)) && !(cancelFirst && type === 'full_refund')).map((type) => (
                            <option key={type} value={type}>{stateOf('resolution', type).label}{type === 'booster_warning' && whoIsWarned}</option>
                          ))}
                        </select>
                      )}
                    </Field>
                    {dispute.another_writes ? <p className="text-sm text-gray-400">{dispute.another_writes}</p> : !waitsForGold && (
                      <Field label="Refund Amount" required={isPart} optional={!isPart} hint={answer.type === 'full_refund' && 'Leave it empty to give back everything that is left.'}>
                        {(control) => (
                          <input
                            {...control} type="number" name="refund_amount" min={0} className="input w-full" value={answer.refund ?? ''}
                            onChange={(e) => setAnswer({ ...answer, refund: e.target.value ? parseInt(e.target.value) : undefined })}
                          />
                        )}
                      </Field>
                    )}
                    <Field label="Resolution Notes" required hint={`At least ${NOTES_AT_LEAST} characters.`}>
                      {(control) => (
                        <textarea
                          {...control} name="resolution_notes" required minLength={NOTES_AT_LEAST} rows={3} className="input w-full" value={answer.notes}
                          onChange={(e) => setAnswer({ ...answer, notes: e.target.value })}
                        />
                      )}
                    </Field>
                    <StillToChoose names={missing} />
                    <div className="flex justify-end gap-2">
                      <button type="button" onClick={close} className="btn-secondary text-sm">Cancel</button>
                      <button type="submit" disabled={missing.some(Boolean)} className="btn-primary text-sm">Resolve Dispute</button>
                    </div>
                  </form>
                )}
              </div>
            )}

            {dispute.status === 'resolved' && dispute.resolution_type && (
              <div className="border-t border-gray-700 pt-4 mt-4 space-y-2">
                <DetailRow label="Resolution"><StatusBadge kind="resolution" status={dispute.resolution_type} /></DetailRow>
                {!!detail?.resolution?.refund_amount && <DetailRow label="Refund" value={refunded(detail.resolution)} gold />}
                {dispute.resolved_at && <DetailRow label="Resolved On" value={formatLocalTime(dispute.resolved_at)} />}
                {detail?.resolution?.notes && (
                  <div className="text-sm">
                    <h4 className="text-gray-400 mb-1">Resolution Notes</h4>
                    <p className="bg-midnight-deep rounded-lg p-3 whitespace-pre-wrap break-words">{detail.resolution.notes}</p>
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </SlidePanel>

      <ConfirmAction
        isOpen={isAsking && !!dispute && !isOver}
        onConfirm={() => dispute && resolve(dispute)}
        onCancel={() => setIsAsking(false)}
        title="Resolve Dispute"
        message={dispute ? whatItDoes(dispute, answer) : ''}
        confirmLabel="Resolve Dispute"
        variant="warning"
        isPending={resolveDisputeMutation.isPending}
      />
    </>
  )
}
