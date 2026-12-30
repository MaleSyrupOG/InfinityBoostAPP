import { useId, useState, type FormEvent } from 'react'
import { useInPlace } from '../../hooks/useInPlace'
import { NOT_RIGHT } from '../../utils/status'

/** Under what the report of a run says of somebody: they say once why it is not right. The leader and the admins read it. With another report
 *  they can say it again, so what they said was of the one of before. */
export default function NotRight({ runStatus, canObject, objection, isPending, error, onSend }: {
  runStatus: string; canObject: boolean; objection: string | null; isPending: boolean; error: string | null; onSend: (text: string) => void
}) {
  const id = useId()
  const form = useInPlace({ isPossible: canObject })
  const [text, setText] = useState('')
  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (text.trim()) onSend(text.trim())
  }
  return (
    <div ref={form.place} tabIndex={-1} className="scroll-my-4 outline-none">
      {objection && (
        <p className="mt-2 text-sm text-yellow-400 break-words">
          You said that {canObject ? 'the report of before' : 'it'} is not right: “{objection}”.
          {!canObject && runStatus === 'reported' && ' An admin looks at it before the run is closed.'}
        </p>
      )}
      {canObject && (form.isOpen ? (
        <form ref={form.form} onSubmit={submit} className="mt-3 space-y-3">
          <label htmlFor={id} className="block text-sm">What happened</label>
          <textarea id={id} className="input w-full" rows={3} maxLength={500} required value={text} onChange={(e) => setText(e.target.value)} />
          <p className="text-sm text-gray-400">Its leader and the admins read it. An admin looks at it before the run is closed.</p>
          {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
          <div className="flex gap-3">
            <button type="button" onClick={form.close} className="btn-secondary flex-1 min-h-[44px]">Cancel</button>
            <button type="submit" disabled={isPending} className="btn-primary flex-1 min-h-[44px] disabled:opacity-50">Send it</button>
          </div>
        </form>
      ) : <button ref={form.button} type="button" onClick={form.open} className="mt-2 text-sm text-wow-gold hover:underline min-h-[44px]">{NOT_RIGHT}</button>)}
    </div>
  )
}
