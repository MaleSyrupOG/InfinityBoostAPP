import { useEffect, useReducer, useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { Crown, Users, Check, Clock3 } from 'lucide-react'
import { Order, adminApi, ordersApi } from '../../../services/api'
import { api } from '../../../services/api/client'
import { useAuth } from '../../../context/AuthContext'
import { ConfirmAction } from '../../../components/admin/shared'
import { BoosterGold } from '../../../components/admin/OrderBoosters'
import Field from '../../../components/ui/Field'
import { FailedQuery } from '../../../components/ui/QueryError'
import StatusBadge from '../../../components/ui/StatusBadge'
import { GAME_ROLES, GAME_ROLE_LABELS } from '../../../utils/wow-constants'
import { stateOf } from '../../../utils/status'
import { rolesText } from '../../../utils/team'
import RollCountdown from './RollCountdown'
import { apiReason } from '../../../utils/apiError'
import { counted, utcDate } from '../../../utils/format'
import { paysThemselves } from '../../../utils/permissions'

interface Team {
  leader: boolean
  /** Whoever invites and removes: the leader and the admins. */
  manager: boolean
  /** Whoever gives more time, changes the leader and takes somebody out once the order has started. */
  admin: boolean
  required: number
  status: string
  /** Until when it can be completed. Null: nobody is missing. */
  deadline: string | null
  /** The places of each role that nobody has, the leader's included. Null: any combination is valid. */
  free: Record<string, number> | null
  candidates: { id: string; name: string; available: boolean; roles: string[]; open_orders: number }[]
  /** Why whoever asks is not one of them, if they would be. */
  cannot_join?: string | null
  members: {
    id: string; booster_id: string; name: string; role: string; plays: string | null; status: string; mine: boolean
    delivery: string | null
    /** Why the team cannot start with them, and what to do. */
    problem: string | null
  }[]
}

/** A change of the team, and what whoever makes it reads. */
interface Change {
  send: () => Promise<unknown>
  said?: string
  isInvitation?: boolean
}
interface Question { title: string; message: string; label: string; change: Change }

const ON_THE_WEB = 'they can answer in My Orders on the website.'
/** How the message of an invitation went in Discord, and what to do about it. */
const DELIVERY: Record<string, string> = {
  waiting: 'Not sent in Discord yet. They can already answer in My Orders on the website.',
  sent: 'Message sent in Discord.',
  dm_closed: `Their private messages are closed. Discord mentioned them in the orders channel, and ${ON_THE_WEB}`,
  not_mentioned: 'Their private messages are closed, and Discord could not mention them. Tell them to answer in My Orders on the website.',
  not_in_server: 'They are not in the Discord server. Ask them to join: the message is sent when they do.',
  failed: `Discord could not send the message. It is tried again, and ${ON_THE_WEB}`,
}

/** By the width of the panel, not of the screen: on the page of the admins it has a narrow column. */
const COLUMNS = 'grid grid-cols-[repeat(auto-fill,minmax(13rem,1fr))]'

const activeOrders = (count: number) => `in ${counted(count, 'active order')}`

/** The team of an order, for whoever is in it and for the admins, who read the gold of each one too. */
export default function TeamPanel({ order, showGold = false }: { order: Order; showGold?: boolean }) {
  const client = useQueryClient()
  const { user } = useAuth()
  const [filter, setFilter] = useState('')
  const [search, setSearch] = useState('')
  const [choice, setChoice] = useState('')
  const [role, setRole] = useState('')
  const [question, setQuestion] = useState<Question | null>(null)
  const [choosesLeader, setChoosesLeader] = useState(false)
  const [, lookAgain] = useReducer((times: number) => times + 1, 0)
  useEffect(() => {
    const timer = setTimeout(() => setSearch(filter.trim()), 300)
    return () => clearTimeout(timer)
  }, [filter])
  const query = useQuery({
    queryKey: ['team', order.id, search],
    queryFn: async () => (await api.get<Team>('/orders/' + order.id + '/team', { params: { search } })).data,
    refetchInterval: order.status === 'confirmed' ? 10000 : false,
    // While a search loads the panel stays, with whoever is typing in it. The team of another order does not.
    placeholderData: (before, last) => last?.queryKey[1] === order.id ? before : undefined,
    retry: false,
  })
  const team = query.data
  const clearChoice = () => {
    setChoice('')
    setRole('')
    setFilter('')
  }
  const { mutate, isPending: busy } = useMutation({
    mutationFn: ({ send }: Change) => send(),
    onSuccess: (_, { said, isInvitation }) => {
      if (said) toast.success(said)
      if (isInvitation || choosesLeader) clearChoice()
      setChoosesLeader(false)
    },
    onError: (err: any) => toast.error(apiReason(err, 'Could not update team')),
    onSettled: async (_, error, { isInvitation }) => {
      setQuestion(null)
      if (!error && isInvitation) {
        await client.invalidateQueries({ queryKey: ['team', order.id] })
        return
      }
      await Promise.all(['team', 'booster-orders', 'orders', 'order', 'admin-orders', 'order-history', 'tracking'].map(key =>
        client.invalidateQueries({ queryKey: [key] })))
    },
  })
  const act = (action: string, data?: { booster_id: string; role: string | null }) => () => ordersApi.teamAction(order.id, action, data)
  if (query.isLoadingError) return <FailedQuery query={query} what="the team" />
  if (!team) return <div className="text-gray-400">Loading team...</div>
  const count = team.members.filter(m => m.status !== 'invited').length
  // Cancelled, or sent on by an admin, the order keeps the team as it was and the API refuses every change.
  const status = order.status === 'confirmed' ? team.status : order.status
  const ready = status === 'ready'
  const editing = status === 'assembling' || ready
  const playing = status === 'in_progress'
  const canInvite = team.manager && editing && team.members.length < team.required && !choosesLeader
  const allowed: string[] = GAME_ROLES.map(({ value }) => value).filter(value => !team.free || team.free[value])
  const chosen = team.candidates.find(c => c.id === choice)
  const leader = team.members.find(m => m.role === 'lead')
  // None if they left the list since they were chosen: the panel is read again every few seconds.
  const nextLeader = team.members.find(m => m.booster_id === choice)?.name ?? chosen?.name
  // An admin decides nothing of their own gold: neither how many share it, nor that they take the place of its leader
  const isAnother = (id: string) => !paysThemselves(user, id)
  const isInIt = team.members.some(m => !isAnother(m.booster_id))
  const isLate = !!team.deadline && utcDate(team.deadline) <= new Date()

  const askToLeave = (m: Team['members'][number]) => {
    const isInvited = m.status === 'invited'
    setQuestion({
      title: m.mine ? 'Leave Team' : isInvited ? 'Withdraw Invitation' : 'Remove Booster',
      label: m.mine ? 'Leave' : isInvited ? 'Withdraw' : 'Remove',
      message: m.mine ? 'Your place will be free for another booster.'
        : playing ? `Remove ${m.name}? They are not paid for this order. It goes back to building its team, and starts again when somebody takes their place.`
          : `${isInvited ? 'Withdraw the invitation of' : 'Remove'} ${m.name}? Their place will be free, and Discord takes them out too.`,
      change: { send: act(m.id + (m.mine ? '/leave' : '/remove')) },
    })
  }
  const askForFewer = () => setQuestion({
    title: 'Start With Fewer',
    label: 'Let Them Start',
    message: `Let the team start with ${count} boosters instead of ${team.required}? The gold is split among them, and whoever has not answered yet loses the invitation. ${leader?.name ?? 'The leader'} starts it.`,
    change: { send: () => adminApi.partialApproveAssembly(order.id), said: `The team can start with ${count} boosters` },
  })
  const askForLeader = (event: FormEvent) => {
    event.preventDefault()
    setQuestion({
      title: 'Change Leader',
      label: 'Change Leader',
      message: `${nextLeader} leads the team from now on. ${leader?.name} is out of it and is not paid for this order.${
        playing ? ' It goes back to building its team, and starts again when it is complete.' : ''}`,
      change: { send: act('leader', { booster_id: choice, role: role || null }), said: `${nextLeader} leads the team now` },
    })
  }
  return (
    <section aria-label="Order team" className="space-y-4">
      <div>
        <div className="flex items-center justify-between gap-2">
          <h3 className="font-bold flex items-center gap-2"><Users size={18} className="shrink-0" aria-hidden="true" /> Team</h3>
          {status && <StatusBadge kind={order.status === 'confirmed' ? 'assembly' : 'order'} status={status} />}
        </div>
        <p className="mt-1 text-sm text-gray-400">{count} of {team.required} places taken</p>
      </div>
      {isLate && (
        <p className="rounded-lg border border-amber-500/50 bg-amber-900/40 p-3 text-sm text-amber-300">
          The time to complete the team ran out. {team.admin ? 'Choose how it goes on.'
            : `An admin can give more time${count > 1 ? ', change the leader or let it start with fewer' : ' or change the leader'}.`}
        </p>
      )}
      {!isLate && team.deadline && (
        <p className="text-sm text-gray-400">
          Time left to complete the team: <span role="timer"><RollCountdown endTime={team.deadline} onEnd={lookAgain} /></span>
        </p>
      )}
      <div className={`${COLUMNS} gap-2`}>
        {team.members.map(m => (
          <div key={m.id} className="bg-black/20 rounded-lg border border-white/10 p-3">
            <div className="flex gap-2 items-center">
              {m.role === 'lead' ? <Crown size={16} className="text-wow-gold" /> :
                m.status === 'invited' ? <Clock3 size={16} className="text-yellow-300" /> :
                  <Check size={16} className="text-emerald-400" />}
              <span className="font-medium truncate">{m.name}{m.mine && ' (you)'}</span>
            </div>
            <div className="flex items-center justify-between gap-2 mt-2 text-sm text-gray-400">
              <span>{[m.role === 'lead' && 'Leader', m.plays && GAME_ROLE_LABELS[m.plays], stateOf('place', m.status).label].filter(Boolean).join(' · ')}</span>
              {m.role !== 'lead' && (editing && (team.manager || m.mine) || playing && team.admin && !m.mine) && (
                <button type="button" disabled={busy} className="max-md:min-h-[44px] text-red-300 underline" onClick={() => askToLeave(m)}>
                  {m.mine ? 'Leave' : m.status === 'invited' ? 'Withdraw' : 'Remove'}
                </button>
              )}
            </div>
            {team.manager && m.status === 'invited' && (
              <p className={`mt-2 text-xs ${m.delivery && m.delivery !== 'sent' ? 'text-amber-300' : 'text-gray-400'}`}>
                {DELIVERY[m.delivery ?? 'waiting']}
              </p>
            )}
            {m.problem && <p className="mt-2 text-xs text-amber-300">{m.problem}</p>}
            {showGold && m.status !== 'invited' && order.order_boosters?.filter(({ id }) => id === m.id).map(place => (
              <div key={place.id} className="mt-2"><BoosterGold place={place} order={order} /></div>
            ))}
          </div>
        ))}
      </div>
      {canInvite && (
        <div className="space-y-3">
          <h4 className="font-medium">Invite a Booster</h4>
          {team.free && <p className="text-sm text-gray-400">Still free: {rolesText(team.free)}</p>}
          <Field label="Search Boosters">
            {control => (
              <input {...control} type="search" className="input" placeholder="By name" maxLength={60} value={filter} onChange={e => { setChoice(''); setFilter(e.target.value) }} />
            )}
          </Field>
          <div className={`${COLUMNS} gap-3`}>
            <Field label="Booster" required hint={team.cannot_join && `${team.cannot_join}.`}>
              {control => (
                <select {...control} className="select" value={choice} onChange={e => setChoice(e.target.value)}>
                  <option value="">Choose a booster</option>
                  {team.candidates.map(c => <option key={c.id} value={c.id}>
                    {[c.name, c.roles.join(', '), !c.available && stateOf('booster', 'unavailable').label.toLowerCase(), c.open_orders > 0 && activeOrders(c.open_orders)].filter(Boolean).join(' · ')}
                  </option>)}
                </select>
              )}
            </Field>
            <Field label="Role" required>
              {control => (
                <select {...control} className="select" value={role} onChange={e => setRole(e.target.value)}>
                  <option value="">Choose a role</option>
                  {allowed.map(key => <option key={key} value={key}>{GAME_ROLE_LABELS[key]}</option>)}
                </select>
              )}
            </Field>
          </div>
          {!!chosen?.open_orders && (
            <p className="text-sm text-amber-300">
              {chosen.name} is {activeOrders(chosen.open_orders)} now. You can invite them all the same.
            </p>
          )}
          <button type="button" className="btn-primary disabled:opacity-50 w-full"
            disabled={busy || !allowed.includes(role) || !chosen}
            onClick={() => mutate({
              send: act('invite', { booster_id: choice, role }), isInvitation: true,
              said: 'Invitation created. This panel says if it arrived in Discord.',
            })}>Send Invitation</button>
        </div>
      )}
      {editing && !ready && <p className="text-sm text-gray-400">Invited boosters can accept in My Orders or Discord. All places must be confirmed before the leader starts.</p>}
      {ready && team.leader && (
        <button className="btn-primary w-full disabled:opacity-50" disabled={busy || team.members.some(m => m.problem)}
          onClick={() => mutate({ send: act('start'), said: 'Team started' })}>Start Team</button>
      )}
      {ready && !team.leader && <p className="text-sm text-gray-400">Waiting for the leader to start.</p>}
      {team.admin && (editing || playing) && (
        <div role="group" aria-label="Admin actions" className="flex flex-wrap gap-2 border-t border-white/10 pt-4">
          {status === 'assembling' && (
            <select className="input !w-auto text-sm" aria-label="Give More Time" value="" disabled={busy}
              onChange={({ target: { value } }) => mutate({
                send: () => adminApi.extendAssemblyTimeout(order.id, Number(value)), said: `The team has ${value} more minutes`,
              })}>
              <option value="" disabled>Give More Time</option>
              <option value="30">30 minutes</option>
              <option value="60">1 hour</option>
              <option value="120">2 hours</option>
            </select>
          )}
          {status === 'assembling' && count > 1 && !isInIt && (
            <button type="button" className="btn-secondary text-sm" disabled={busy} onClick={askForFewer}>Start With Fewer</button>
          )}
          <button type="button" className="btn-secondary text-sm" aria-expanded={choosesLeader} disabled={busy}
            onClick={() => { clearChoice(); setChoosesLeader(!choosesLeader) }}>Change Leader</button>
          {status === 'assembling' && count > 1 && isInIt && (
            <p className="w-full text-sm text-gray-400">You are in this team: another admin, or the owner, lets it start with fewer.</p>
          )}
        </div>
      )}
      {team.admin && (editing || playing) && choosesLeader && (
        <form aria-label="Change leader" className="space-y-3" onSubmit={askForLeader}>
          <Field label="Search Boosters">
            {control => (
              <input {...control} type="search" className="input" placeholder="By name" maxLength={60} value={filter} onChange={e => { setChoice(''); setFilter(e.target.value) }} />
            )}
          </Field>
          <Field label="New Leader" required hint={leader && isAnother(leader.booster_id) && user && !isAnother(user.id) && 'If it is you, another admin, or the owner, chooses you.'}>{control => (
            <select {...control} className="select" value={choice} onChange={e => { setRole(''); setChoice(e.target.value) }}>
              <option value="">Choose the new leader</option>
              <optgroup label="In the team, with the role they have">
                {team.members.filter(m => m.role !== 'lead' && isAnother(m.booster_id)).map(m => <option key={m.id} value={m.booster_id}>
                  {[m.name, m.plays && GAME_ROLE_LABELS[m.plays], m.status === 'invited' && 'invited'].filter(Boolean).join(' · ')}
                </option>)}
              </optgroup>
              <optgroup label="Other boosters">
                {team.candidates.filter(c => isAnother(c.id)).map(c => <option key={c.id} value={c.id}>
                  {[c.name, !c.available && stateOf('booster', 'unavailable').label.toLowerCase(), c.open_orders > 0 && activeOrders(c.open_orders)].filter(Boolean).join(' · ')}
                </option>)}
              </optgroup>
            </select>
          )}</Field>
          {chosen && !team.members.some(m => m.booster_id === choice) && (
            <Field label="Role of the New Leader">{control => (
              <select {...control} className="select" value={role} onChange={e => setRole(e.target.value)}>
                <option value="">{leader?.plays ? `${GAME_ROLE_LABELS[leader.plays]}, like ${leader.name}` : 'Any role'}</option>
                {allowed.filter(key => key !== leader?.plays).map(key => <option key={key} value={key}>{GAME_ROLE_LABELS[key]}</option>)}
              </select>
            )}</Field>
          )}
          <button className="btn-primary w-full disabled:opacity-50" disabled={busy || !nextLeader}>Change Leader</button>
        </form>
      )}
      <ConfirmAction
        isOpen={!!question}
        title={question?.title ?? ''}
        message={question?.message ?? ''}
        confirmLabel={question?.label}
        isPending={busy}
        onConfirm={() => question && mutate(question.change)}
        onCancel={() => setQuestion(null)}
      />
    </section>
  )
}
