import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { Crown, Users, Check, Clock3 } from 'lucide-react'
import { Order, ordersApi } from '../../../services/api'
import { api } from '../../../services/api/client'

interface Team {
  leader: boolean
  required: number
  status: string
  template: Record<string, number> | null
  candidates: { id: string; name: string; available: boolean; roles: string[] }[]
  members: {
    id: string; name: string; role: string; status: string; mine: boolean; expired: boolean
  }[]
}

const roles: Record<string, string> = { tank: 'Tank', healer: 'Healer', mdps: 'Melee DPS', rdps: 'Ranged DPS' }

export default function TeamPanel({ order }: { order: Order }) {
  const client = useQueryClient()
  const [filter, setFilter] = useState('')
  const [search, setSearch] = useState('')
  const [choice, setChoice] = useState('')
  const [role, setRole] = useState('')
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
        toast.success('Invitation created. Waiting for the booster to accept.')
      }
      if (action === 'start') toast.success('Team started')
    },
    onError: (err: any) => toast.error(err.response?.data?.detail || 'Could not update team'),
    onSettled: async (_, error, action) => {
      if (!error && action === 'invite') {
        await client.invalidateQueries({ queryKey: ['team', order.id] })
        return
      }
      await Promise.all(['team', 'booster-orders', 'orders', 'tracking'].map(key =>
        client.invalidateQueries({ queryKey: [key] })))
    },
  })
  if (isError) return <button className="text-amber-400" onClick={() => refetch()}>Refresh team</button>
  if (!team) return <div className="text-gray-400">Loading team…</div>
  const count = team.members.filter(m => m.status !== 'invited').length
  const ready = team.status === 'ready'
  const editing = team.status === 'assembling' || ready
  const canInvite = team.leader && editing && team.members.length < team.required
  const allowed = Object.keys(roles).filter(r => !team.template ||
    (team.template[r] || 0) > team.members.filter(m => m.role === r).length)
  const busy = mutate.isPending
  return (
    <section aria-label="Order team" className="space-y-4">
      <div className="flex items-center justify-between gap-2">
        <h3 className="font-bold flex items-center gap-2"><Users size={18} /> Team · {count}/{team.required}</h3>
        <span className={ready ? 'text-green-400' : 'text-wow-gold'}>
          {ready ? 'Ready to start' : team.status?.replace('_', ' ')}
        </span>
      </div>
      <div className="grid gap-2 sm:grid-cols-2">
        {team.members.map(m => (
          <div key={m.id} className="bg-black/20 rounded-lg border border-white/10 p-3">
            <div className="flex gap-2 items-center">
              {m.role === 'lead' ? <Crown size={16} className="text-wow-gold" /> :
                m.status === 'invited' ? <Clock3 size={16} className="text-yellow-300" /> :
                  <Check size={16} className="text-emerald-400" />}
              <span className="font-medium truncate">{m.name}{m.mine && ' (you)'}</span>
            </div>
            <div className="flex justify-between gap-2 mt-2 text-sm text-gray-400">
              <span>{roles[m.role] || 'Leader'} · {m.expired ? 'expired' : m.status}</span>
              {editing && m.role !== 'lead' && (team.leader || m.mine) && (
                <button disabled={busy} className="text-red-300 underline" onClick={() => {
                  if (window.confirm(m.mine ? 'Leave this group?' : 'Remove ' + m.name + ' from the group?')) {
                    mutate.mutate(m.id + (m.mine ? '/leave' : '/remove'))
                  }
                }}>{m.mine ? 'Leave' : m.status === 'invited' ? 'Revoke' : 'Remove'}</button>
              )}
            </div>
          </div>
        ))}
      </div>
      {canInvite && (
        <div className="space-y-3">
          <h4 className="text-wow-gold font-medium">Invite a booster</h4>
          <input type="search" className="input w-full" aria-label="Search boosters" placeholder="Search boosters by name"
            maxLength={60} value={filter} onChange={e => { setChoice(''); setFilter(e.target.value) }} />
          <div className="grid sm:grid-cols-2 gap-3">
            <select className="input w-full" aria-label="Team booster" value={choice} onChange={e => setChoice(e.target.value)}>
              <option value="">Select booster</option>
              {team.candidates.map(c => <option key={c.id} value={c.id}>
                {c.name}{c.roles?.length ? ' · ' + c.roles.join(', ') : ''}{c.available ? '' : ' · away'}
              </option>)}
            </select>
            <select className="input w-full" aria-label="Team role" value={role} onChange={e => setRole(e.target.value)}>
              <option value="">Choose role</option>
              {allowed.map(key => <option key={key} value={key}>{roles[key]}</option>)}
            </select>
          </div>
          <button type="button" className="btn-primary disabled:opacity-50 w-full"
            disabled={busy || !allowed.includes(role) || !team.candidates.some(c => c.id === choice)}
            onClick={() => mutate.mutate('invite')}>Send Invitation</button>
        </div>
      )}
      {editing && !ready && <p className="text-sm text-gray-400">Invited boosters can accept in Assigned or Discord. All places must be confirmed before the leader starts.</p>}
      {ready && team.leader && <button className="btn-primary w-full" disabled={busy} onClick={() => mutate.mutate('start')}>Start Group</button>}
      {ready && !team.leader && <p className="text-sm text-gray-400">Waiting for the leader to start.</p>}
      {order.status === 'in_progress' && !team.leader && order.current_step &&
        <p className="text-sm text-gray-300">Current stage · {order.current_step.replace(/_/g, ' ')}</p>}
    </section>
  )
}
