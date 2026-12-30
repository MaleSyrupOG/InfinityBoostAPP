import { useId, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { addonApi, type ArrivedMail as Mail, type Giver } from '../../services/api'
import { apiReason } from '../../utils/apiError'
import { formatDateTime, formatGold, showTimes } from '../../utils/format'
import { refreshHandOvers } from '../../utils/handOver'
import { BOX, CODE, MAIN, QUIET } from './GoldByMail'

interface Choice {
  ticked: boolean
  givenBy: Giver | null
}

const outcomeOf = (mail: Mail, givenBy: Giver | null) => mail.outcomes.find((one) => one.given_by === givenBy)

function Row({ mail, choice, onChange }: { mail: Mail; choice: Choice; onChange: (choice: Choice) => void }) {
  const group = useId() // two mails can be alike in everything
  const outcome = outcomeOf(mail, choice.givenBy)
  const name = mail.order_number ?? mail.code
  const canTick = !!outcome && !outcome.why_not
  return (
    <li className="flex items-start gap-3 rounded border border-gray-700/50 p-3">
      {!mail.why_not && (
        <input
          type="checkbox" aria-label={`Write down ${name}`} checked={choice.ticked && canTick} disabled={!canTick}
          onChange={(event) => onChange({ ...choice, ticked: event.target.checked })} className="mt-1 rounded border-gray-600 bg-wow-accent"
        />
      )}
      <div className="min-w-0 space-y-1">
        <p>
          <span className="font-mono text-white">{name}</span> <span className="text-wow-gold font-medium">{formatGold(mail.gold)}</span> from {mail.sender}
          <span className="text-gray-500"> · {formatDateTime(mail.arrived_at)}</span>
        </p>
        {mail.order_number && <p className="text-xs text-gray-400">{mail.service}, of {mail.customer}{mail.advertiser && `. Its advertiser is ${mail.advertiser}`}</p>}
        {mail.why_not && <p className="text-red-400">{mail.why_not}</p>}
        {!mail.why_not && mail.outcomes.length > 1 && (
          <fieldset className="flex flex-wrap gap-x-4 gap-y-1">
            <legend className="sr-only">Who gave the gold of {name}?</legend>
            {mail.outcomes.map((one) => (
              <label key={one.given_by} className="flex items-center gap-2">
                <input
                  type="radio" name={group} checked={choice.givenBy === one.given_by}
                  onChange={() => onChange({ givenBy: one.given_by, ticked: !one.why_not && !mail.doubts.length })} className="border-gray-600 bg-wow-accent"
                />
                {one.given_by === 'advertiser' ? `${mail.advertiser}, its advertiser` : `${mail.customer}, its customer`}
              </label>
            ))}
          </fieldset>
        )}
        {!mail.why_not && outcome && <p className={outcome.why_not ? 'text-red-400' : 'text-green-400'}>{outcome.why_not ?? outcome.happens}</p>}
        {mail.doubts.map((doubt) => <p key={doubt} className="text-yellow-300">{showTimes(doubt)}</p>)}
        {mail.notes.map((note) => <p key={note} className="text-gray-400">{note}</p>)}
      </div>
    </li>
  )
}

/** What the addon of an admin saw in their mailbox: they read what each mail would do, and say yes to the ones that are right. Nothing is
 *  written down before. */
export default function ArrivedMail() {
  const queryClient = useQueryClient()
  const [isOpen, setIsOpen] = useState(false)
  const [code, setCode] = useState('')
  const [choices, setChoices] = useState<Choice[]>([])
  const write = useMutation({
    mutationFn: () => {
      const { character, mails } = look.data!.data
      const ticked = mails.flatMap((mail, at) => {
        const { ticked: yes, givenBy } = choices[at]
        if (!yes || !givenBy || outcomeOf(mail, givenBy)?.why_not !== null) return []
        return [{
          sender: mail.sender, code: mail.code, copper: mail.copper, at: mail.at, arrived_before: mail.arrived_before ?? 0, given_by: givenBy, sure: mail.doubts.length > 0,
          give_back: !!outcomeOf(mail, givenBy)?.gives_back,
        }]
      })
      return addonApi.writeArrived(character, ticked)
    },
    onSuccess: () => look.reset(), // the code stays: one can be refused, or left for later, and the addon does not copy it again by itself
    onSettled: () => refreshHandOvers(queryClient),
  })
  const look = useMutation({
    mutationFn: () => addonApi.arrived(code),
    onSuccess: ({ data }) => setChoices(data.mails.map((mail) => ({ ticked: mail.tick, givenBy: mail.given_by }))),
  })
  const mails = look.data?.data.mails
  const count = (mails ?? []).filter((mail, at) => choices[at]?.ticked && outcomeOf(mail, choices[at].givenBy)?.why_not === null).length
  const answer = write.data?.data

  return (
    <div>
      <button type="button" aria-expanded={isOpen} onClick={() => setIsOpen(!isOpen)} className={QUIET}>Paste What Arrived in Your Mail</button>
      {isOpen && (
        <section aria-label="What arrived in your mail" className={BOX}>
          {!mails && (
            <form className="space-y-3" onSubmit={(event) => { event.preventDefault(); write.reset(); look.mutate() }}>
              <p className="text-gray-400">In the game, open your mailbox and type /ib arrived. A mail can take an hour to arrive.</p>
              <label className="block">
                <span className="block text-xs text-gray-400 mb-1">Code of /ib arrived</span>
                <textarea
                  rows={3} value={code} onChange={(event) => setCode(event.target.value)} onFocus={(event) => event.target.select()}
                  placeholder="[IBArrived:1]…" spellCheck={false} className={CODE}
                />
              </label>
              <button type="submit" disabled={!code.trim() || look.isPending} className={MAIN}>{look.isPending ? 'Reading...' : 'Look at It'}</button>
              {look.isError && <p role="alert" className="text-red-400">{apiReason(look.error, 'It could not be read. Try again.')}</p>}
            </form>
          )}
          {mails && (
            <>
              <p>Nothing is written down yet. Leave the tick in the ones that are right.</p>
              <ul className="space-y-2">
                {mails.map((mail, at) => (
                  <Row key={at} mail={mail} choice={choices[at]} onChange={(choice) => setChoices(choices.map((one, n) => (n === at ? choice : one)))} />
                ))}
              </ul>
              {write.isError && (
                <p role="alert" className="text-red-400">{apiReason(write.error, 'Some may be written down already. Paste the same code again: it says which ones are.')}</p>
              )}
              <div className="flex flex-wrap gap-2">
                <button type="button" disabled={count === 0 || write.isPending} onClick={() => write.mutate()} className={MAIN}>
                  {write.isPending ? 'Saving...' : `Write Down ${count}`}
                </button>
                <button type="button" onClick={() => look.reset()} className={QUIET}>Paste Another</button>
              </div>
            </>
          )}
          {answer && (
            <>
              <p role="status" className="font-medium text-white">{answer.says}</p>
              <ul className="space-y-1">
                {answer.rows.map((row, at) => (
                  <li key={at}>
                    <span className="font-mono text-white">{row.order_number ?? 'A mail'}</span> {formatGold(row.gold)}{' '}
                    <span className={row.outcome === 'done' ? 'text-green-400' : 'text-red-400'}>{showTimes(row.says)}</span>
                  </li>
                ))}
              </ul>
            </>
          )}
        </section>
      )}
    </div>
  )
}
