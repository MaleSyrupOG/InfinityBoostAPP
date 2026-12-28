import { useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Copy, Link } from 'lucide-react'
import { toast } from 'sonner'
import { customerApi } from '../../services/api'
import { QUERY_KEYS } from '../../constants/queryKeys'
import { apiReason } from '../../utils/apiError'
import { formatGold } from '../../utils/format'
import QueryError from '../ui/QueryError'

async function copy(what: 'Link' | 'Code', text: string) {
  try {
    await navigator.clipboard.writeText(text) // there is no clipboard at all without https
    toast.success(`${what} copied`)
  } catch {
    toast.error('Your browser does not let the page copy it')
  }
}

/** The code of a customer, with its link, and the one of whoever brought them. The API says the rule: an admin can change it. */
export default function FriendRewardCard() {
  const { data, isLoading, isError, error, refetch, isFetching } = useQuery({
    queryKey: QUERY_KEYS.referral,
    queryFn: () => customerApi.getReferralInfo(),
  })
  const { data: balance } = useQuery({
    queryKey: ['loyalty-balance'],
    queryFn: () => customerApi.getLoyaltyBalance(),
  })

  if (isLoading) return <div className="card p-6 h-40 animate-pulse" aria-hidden="true" />

  const info = data?.data
  if (info && !info.reward && !info.used && info.referrals.length === 0) return null

  return (
    <div role="region" aria-label="Bring a friend" className="card p-6 space-y-4">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <h3 className="text-lg font-bold text-white">Bring a friend</h3>
        {balance && <span className="text-sm text-gray-400">Milestone balance: {formatGold(balance.data.balance)}</span>}
      </div>

      {isError || !info ? (
        <QueryError error={error} onRetry={() => refetch()} what="your code" retrying={isFetching} />
      ) : (
        <>
          {info.reward && info.link && (
            <>
              <p className="text-white font-medium">{info.reward}</p>
              <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
                <button type="button" className="btn-primary inline-flex items-center gap-2" onClick={() => copy('Link', info.link!)}>
                  <Link size={16} aria-hidden="true" /> Copy link
                </button>
                <div className="flex items-center gap-2">
                  <code className="bg-midnight-deep border border-midnight-purple/30 rounded-lg px-4 py-2.5 text-wow-gold font-bold tracking-wider">
                    {info.referral_code}
                  </code>
                  <button
                    type="button"
                    className="btn-secondary inline-flex items-center gap-2"
                    onClick={() => copy('Code', info.referral_code)}
                  >
                    <Copy size={16} aria-hidden="true" /> Copy code
                  </button>
                </div>
              </div>
              <p className="text-sm text-gray-300">Whoever opens your link has no code to write.</p>
            </>
          )}
          <p className="text-sm text-gray-400">{info.how_it_works}</p>

          {info.referrals.length > 0 && (
            <ul className="divide-y divide-gray-800 text-sm">
              {info.referrals.map((friend) => (
                <li key={`${friend.username}-${friend.joined_at}`} className="flex flex-wrap justify-between gap-x-4 gap-y-1 py-2">
                  <span className="text-white font-medium break-all">{friend.username}</span>
                  {friend.claimed ? (
                    <span className={friend.reward ? 'text-wow-gold' : 'text-gray-400'}>You got {formatGold(friend.reward)}</span>
                  ) : (
                    <span className="text-gray-400">Waiting for their order: {friend.promise}</span>
                  )}
                </li>
              ))}
            </ul>
          )}

          {info.used && (
            <p className="text-sm text-gray-300">
              You used the code of a friend, and {info.used.claimed
                ? `you got ${formatGold(info.used.reward)}.`
                : `it waits for your order: ${info.used.promise}`}
            </p>
          )}
          {info.can_use_code && <UseCode />}
        </>
      )}
    </div>
  )
}

function UseCode() {
  const queryClient = useQueryClient()
  const [code, setCode] = useState('')
  const using = useMutation({
    mutationFn: () => customerApi.applyReferralCode(code.trim()),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: QUERY_KEYS.referral }),
  })

  const submit = (event: FormEvent) => {
    event.preventDefault()
    using.mutate()
  }

  return (
    <form onSubmit={submit} className="border-t border-gray-800 pt-4">
      <label htmlFor="friend-code" className="block text-sm font-medium mb-1">Did a friend give you their code?</label>
      <div className="flex flex-col sm:flex-row gap-2">
        <input
          id="friend-code"
          className="input sm:max-w-xs"
          maxLength={20}
          value={code}
          aria-describedby="friend-code-note"
          onChange={(event) => {
            setCode(event.target.value.toUpperCase())
            using.reset()
          }}
        />
        <button type="submit" className="btn-secondary disabled:opacity-50" disabled={!code.trim() || using.isPending}>
          {using.isPending ? 'Checking…' : 'Use code'}
        </button>
      </div>
      <p id="friend-code-note" className="text-xs text-gray-500 mt-1">Before your first order. You can write it in the order too.</p>
      {using.isError && (
        <p role="alert" className="text-sm text-red-400 mt-2">{apiReason(using.error, 'The code could not be used. Please try again.')}</p>
      )}
    </form>
  )
}
