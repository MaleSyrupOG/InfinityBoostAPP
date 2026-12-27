import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { Crown, Users, Check, Clock3 } from 'lucide-react'
import { Order, ordersApi } from '../../../services/api'
import { api } from '../../../services/api/client'
import { ConfirmAction } from '../../../components/admin/shared'
import { GAME_ROLES, GAME_ROLE_LABELS } from '../../../utils/wow-constants'
import { rolesText } from '../../../utils/team'

interface Team {
  leader: boolean
  /** Whoever invites and removes: the leader and the admins. */
  manager: boolean
  required: number
  status: string
  /** The places of each role that nobody has, the leader's included. Null: any combination is valid. */
  free: Record<string, number> | null
  candidates: { id: string; name: string; available: boolean; roles: string[]; open_orders: number }[]
  members: {
    id: string; name: string; role: string; plays: string | null; status: string; mine: boolean
    delivery: string | null
  }[]
}

const ON_THE_WEB = 'they can answer in Assigned on the website.'
/** How the message of an invitation went in Discord, and what to do about it. */
const DELIVERY: Record<string, string> = {
  waiting: 'Not sent in Discord yet. They can already answer in Assigned on the website.',
  sent: 'Message sent in Discord.',
  dm_closed: `Their private messages are closed. Discord mentioned them in the orders channel, and ${ON_THE_WEB}`,
  not_mentioned: 'Their private messages are closed, and Discord could not mention them. Tell them to answer in Assigned on the website.',
  not_in_server: 'They are not in the Discord server. Ask them to join: the message is sent when they do.',
  failed: `Discord could not send the message. It is tried again, and ${ON_THE_WEB}`,
}

/** By the width of the panel, not of the screen: on the page of the admins it has a narrow column. */
const COLUMNS = 'grid grid-cols-[repeat(auto-fill,minmax(13rem,1fr))]'

const activeOrders = (count: number) => `in ${count} active order${count > 1 ? 's' : ''}`

/** The team of an order, for whoever is in it and for the admins. */
export default function TeamPanel({ order }: { order: Order }) {
  const client = useQueryClient()
  const [filter, setFilter] = useState('')
  const [search, setSearch] = useState('')
  const [choice, setChoice] = useState('')
  const [role, setRole] = useState('')
  const [leaving, setLeaving] = useState<Team['members'][number] | null>(null)
  useEffect(() => {
    const timer = setTimeout(() => setSearch(filter.trim()), 300)
    return () => clearTimeout(timer)
  }, [filter])
  const { data: team, isError, refetch } = useQuery({
    queryKey: ['team', order.id, search],
    queryFn: async () => (await api.get<Team>('/orders/' + order.id + '/team', { params: { search } })).data,
    refetchInterval: order.status === 'confirmed' ? 10000 : false,
    retry: false,
  })
  const mutate = useMutation({
    mutationFn: (action: string) => ordersApi.teamAction(order.id, action,
      action === 'invite' ? { booster_id: choice, role } : undefined),
    onSuccess: (_, action) => {
      if (action === 'invite') {
        setChoice('')
        setRole('')
        setFilter('')
        toast.success('Invitation created. This panel says if it arrived in Discord.')
      }
      if (action === 'start') toast.success('Team started')
    },
    onError: (err: any) => toast.error(err.response?.data?.detail || 'Could not update team'),
    onSettled: async (_, error, action) => {
      setLeaving(null)
      if (!error && action === 'invite') {
        await client.invalidateQueries({ queryKey: ['team', order.id] })
        return
      }
      await Promise.all(['team', 'booster-orders', 'orders', 'order', 'admin-orders', 'tracking'].map(key =>
        client.invalidateQueries({ queryKey: [key] })))
    },
  })
  if (isError) return <button className="text-amber-400" onClick={() => refetch()}>Refresh team</button>
  if (!team) return <div className="text-gray-400">Loading team…</div>
  const count = team.members.filter(m => m.status !== 'invited').length
  // Cancelled, or sent on by an admin, the order keeps the team as it was and the API refuses every change.
  const status = order.status === 'confirmed' ? team.status : order.status
  const ready = status === 'ready'
  const editing = status === 'assembling' || ready
  const canInvite = team.manager && editing && team.members.length < team.required
  const allowed: string[] = GAME_ROLES.map(({ value }) => value).filter(value => !team.free || team.free[value])
  const chosen = team.candidates.find(c => c.id === choice)
  const busy = mutate.isPending
  return (
    <section aria-label="Order team" className="space-y-4">
      <div className="flex items-center justify-between gap-2">
        <h3 className="font-bold flex items-center gap-2"><Users size={18} /> Team · {count}/{team.required}</h3>
        <span className={ready ? 'text-green-400' : 'text-wow-gold'}>
          {ready ? 'Ready to start' : status?.replace('_', ' ')}
        </span>
      </div>
      <div className={`${COLUMNS} gap-2`}>
        {team.members.map(m => (
          <div key={m.id} className="bg-black/20 rounded-lg border border-white/10 p-3">
            <div className="flex gap-2 items-center">
              {m.role === 'lead' ? <Crown size={16} className="text-wow-gold" /> :
                m.status === 'invited' ? <Clock3 size={16} className="text-yellow-300" /> :
                  <Check size={16} className="text-emerald-400" />}
              <span className="font-medium truncate">{m.name}{m.mine && ' (you)'}</span>
            </div>
            <div className="flex justify-between gap-2 mt-2 text-sm text-gray-400">
              <span>{[m.role === 'lead' && 'Leader', m.plays && GAME_ROLE_LABELS[m.plays], m.status].filter(Boolean).join(' · ')}</span>
              {editing && m.role !== 'lead' && (team.manager || m.mine) && (
                <button disabled={busy} className="text-red-300 underline" onClick={() => setLeaving(m)}>
                  {m.mine ? 'Leave' : m.status === 'invited' ? 'Revoke' : 'Remove'}
                </button>
              )}
            </div>
            {team.manager && m.status === 'invited' && (
              <p className={`mt-2 text-xs ${m.delivery && m.delivery !== 'sent' ? 'text-amber-300' : 'text-gray-400'}`}>
                {DELIVERY[m.delivery ?? 'waiting']}
              </p>
            )}
          </div>
        ))}
      </div>
      {canInvite && (
        <div className="space-y-3">
          <h4 className="text-wow-gold font-medium">Invite a booster</h4>
          {team.free && <p className="text-sm text-gray-400">Still free: {rolesText(team.free)}</p>}
          <input type="search" className="input w-full" aria-label="Search boosters" placeholder="Search boosters by name"
            maxLength={60} value={filter} onChange={e => { setChoice(''); setFilter(e.target.value) }} />
          <div className={`${COLUMNS} gap-3`}>
            <select className="input w-full" aria-label="Team booster" value={choice} onChange={e => setChoice(e.target.value)}>
              <option value="">Select booster</option>
              {team.candidates.map(c => <option key={c.id} value={c.id}>
                {[c.name, c.roles.join(', '), !c.available && 'away', c.open_orders > 0 && activeOrders(c.open_orders)].filter(Boolean).join(' · ')}
              </option>)}
            </select>
            <select className="input w-full" aria-label="Team role" value={role} onChange={e => setRole(e.target.value)}>
              <option value="">Choose role</option>
              {allowed.map(key => <option key={key} value={key}>{GAME_ROLE_LABELS[key]}</option>)}
            </select>
          </div>
          {!!chosen?.open_orders && (
            <p className="text-sm text-amber-300">
              {chosen.name} is {activeOrders(chosen.open_orders)} now. You can invite them all the same.
            </p>
          )}
          <button type="button" className="btn-primary disabled:opacity-50 w-full"
            disabled={busy || !allowed.includes(role) || !chosen}
            onClick={() => mutate.mutate('invite')}>Send Invitation</button>
        </div>
      )}
      {editing && !ready && <p className="text-sm text-gray-400">Invited boosters can accept in Assigned or Discord. All places must be confirmed before the leader starts.</p>}
      {ready && team.leader && <button className="btn-primary w-full" disabled={busy} onClick={() => mutate.mutate('start')}>Start Group</button>}
      {ready && !team.leader && <p className="text-sm text-gray-400">Waiting for the leader to start.</p>}
      {order.status === 'in_progress' && !team.leader && order.current_step &&
        <p className="text-sm text-gray-300">Current stage · {order.current_step.replace(/_/g, ' ')}</p>}
      <ConfirmAction
        isOpen={!!leaving}
        title={leaving?.mine ? 'Leave Group' : leaving?.status === 'invited' ? 'Revoke Invitation' : 'Remove Booster'}
        message={leaving?.mine ? 'Your place will be free for another booster.'
          : `${leaving?.status === 'invited' ? 'Take back the invitation of' : 'Remove'} ${leaving?.name}? Their place will be free, and Discord takes them out too.`}
        confirmLabel={leaving?.mine ? 'Leave' : leaving?.status === 'invited' ? 'Revoke' : 'Remove'}
        isPending={busy}
        onConfirm={() => leaving && mutate.mutate(leaving.id + (leaving.mine ? '/leave' : '/remove'))}
        onCancel={() => setLeaving(null)}
      />
    </section>
  )
}
