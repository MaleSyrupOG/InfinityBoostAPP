import { useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import type { AxiosResponse } from 'axios'
import { addonApi, type GoldList, type SentAnswer } from '../../services/api'
import { apiReason } from '../../utils/apiError'
import { copy } from '../../utils/copy'
import { counted, formatGold, showTimes } from '../../utils/format'

const button = 'text-xs px-3 py-2 rounded font-medium transition-colors disabled:opacity-50 min-h-[36px]'
export const QUIET = `${button} bg-wow-accent hover:bg-gray-600`
export const MAIN = `${button} bg-green-600 hover:bg-green-700 text-white`
export const BOX = 'mt-3 rounded-lg border border-gray-700/50 bg-black/20 p-3 space-y-3 text-sm text-gray-300 break-words'

/** A code is long and nobody reads it: it is only to be pasted, or to be seen whole if the browser does not copy it. */
export const CODE = 'input w-full font-mono text-xs'

const OUTCOMES = { done: 'text-green-400', already: 'text-gray-400', refused: 'text-red-400' }

function List({ list }: { list: GoldList }) {
  return (
    <section aria-label="Gold list for the addon" className={BOX}>
      {list.code === null ? <p>There is nothing to send with the addon now.</p> : (
        <>
          <p className="font-medium text-white">{counted(list.mails.length, 'mail')}, {formatGold(list.total)}</p>
          <ul className="space-y-1 max-h-48 overflow-y-auto">
            {list.mails.map((mail) => (
              <li key={`${mail.what}-${mail.subject}`}>
                <span className="text-white">{mail.what}</span> <span className="text-wow-gold">{formatGold(mail.gold)}</span> to {mail.to}
              </li>
            ))}
          </ul>
        </>
      )}
      {list.left_out.length > 0 && (
        <div>
          <p className="text-gray-400">Not in the list</p>
          <ul className="space-y-1">
            {list.left_out.map((one, at) => <li key={at}>{one.what}{one.gold !== null && ` ${formatGold(one.gold)}`}: {one.why}</li>)}
          </ul>
        </div>
      )}
      {list.code !== null && (
        <>
          <ol className="list-decimal list-inside space-y-1">
            {list.how.map((step) => <li key={step}>{step}</li>)}
          </ol>
          <textarea aria-label="Code for the addon" readOnly rows={2} value={list.code} onFocus={(event) => event.target.select()} className={CODE} />
          <button type="button" onClick={() => copy('Code', list.code!)} className={MAIN}>Copy the Code</button>
        </>
      )}
    </section>
  )
}

function Paste({ onSaid }: { onSaid: () => void }) {
  const [code, setCode] = useState('')
  const [answer, setAnswer] = useState<SentAnswer | null>(null)
  const say = useMutation({
    mutationFn: () => addonApi.sent(code),
    onSuccess: ({ data }) => {
      setAnswer(data)
      if (data.rows.every((row) => row.outcome !== 'refused')) setCode('') // a refusal can say to paste it again
      onSaid()
    },
  })
  return (
    <section aria-label="The code of the addon" className={BOX}>
      <form className="space-y-3" onSubmit={(event) => { event.preventDefault(); setAnswer(null); say.mutate() }}>
        <label className="block">
          <span className="block text-xs text-gray-400 mb-1">Code that the addon gave you</span>
          <textarea
            rows={3} value={code} onChange={(event) => setCode(event.target.value)} onFocus={(event) => event.target.select()}
            placeholder="[IBSent:1]…" spellCheck={false} className={CODE}
          />
        </label>
        <button type="submit" disabled={!code.trim() || say.isPending} className={MAIN}>{say.isPending ? 'Saving...' : 'Save It'}</button>
      </form>
      {say.isError && <p role="alert" className="text-red-400">{apiReason(say.error, 'It could not be saved. You can paste the same code again: nothing is said twice.')}</p>}
      {answer && (
        <>
          <p role="status" className="font-medium text-white">{[answer.says, answer.left].filter(Boolean).join(' ')}</p>
          <ul className="space-y-1">
            {answer.rows.map((row, at) => (
              <li key={at}><span className="text-white">{row.what}</span> {formatGold(row.gold)} <span className={OUTCOMES[row.outcome]}>{showTimes(row.says)}</span></li>
            ))}
          </ul>
        </>
      )}
    </section>
  )
}

interface GoldByMailProps {
  load: () => Promise<AxiosResponse<GoldList>>
  /** What was said of the gold changes these pages. */
  onSaid: () => void
  /** There is something to send. Without it, only what was sent can still be said. */
  canCopy?: boolean
}

/** The gold of a list goes by mail with the addon of the game, and the code that it gives back says it for all of them at once. Everything
 *  that this does has its own button too. */
export default function GoldByMail({ load, onSaid, canCopy = true }: GoldByMailProps) {
  const [open, setOpen] = useState<'list' | 'paste' | null>(null)
  const read = useMutation({ mutationFn: load, onSuccess: () => setOpen('list') })
  return (
    <div>
      <div className="flex flex-wrap gap-2">
        {canCopy && (
          <button type="button" disabled={read.isPending} onClick={() => read.mutate()} className={QUIET}>
            {read.isPending ? 'Loading...' : 'Copy for the Addon'}
          </button>
        )}
        <button type="button" aria-expanded={open === 'paste'} onClick={() => setOpen(open === 'paste' ? null : 'paste')} className={QUIET}>
          Paste the Code of the Addon
        </button>
      </div>
      {read.isError && <p role="alert" className="mt-2 text-sm text-red-400">{apiReason(read.error, 'The list could not be read. Try again.')}</p>}
      {open === 'list' && read.data && <List list={read.data.data} />}
      {open === 'paste' && <Paste onSaid={onSaid} />}
    </div>
  )
}
