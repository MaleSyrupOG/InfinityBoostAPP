import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { X } from 'lucide-react'
import { StillToChoose } from '../../components/Choice'
import AddFiles from '../../components/admin/AddFiles'
import { useToast } from '../../components/admin/shared'
import BlockTitle from '../../components/ui/BlockTitle'
import Field from '../../components/ui/Field'
import { QUERY_KEYS } from '../../constants/queryKeys'
import { useAuth } from '../../context/AuthContext'
import { operationsApi, type Order } from '../../services/api'
import { apiReason, cameNoAnswer } from '../../utils/apiError'
import { MAX_EVIDENCE_FILES, sendEvidence } from '../../utils/evidence'
import { DISPUTE_CATEGORIES } from '../../utils/status'

/** As many letters as the API asks for. */
const SUBJECT_AT_LEAST = 3, DESCRIPTION_AT_LEAST = 10

interface OpenDisputeFormProps {
  order: Order
  /** It is open, or there was one already. */
  onDone: () => void
  onClose: () => void
}

/** A dispute that an admin opens for the customer of this order: what a customer writes in their own (DisputesPage.tsx), with who reads it. */
export default function OpenDisputeForm({ order, onDone, onClose }: OpenDisputeFormProps) {
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const { addToast } = useToast()
  const [category, setCategory] = useState('')
  const [subject, setSubject] = useState('')
  const [description, setDescription] = useState('')
  const [files, setFiles] = useState<File[]>([])
  const customer = order.customer_discord_username || 'The customer'
  const isOwn = order.customer_id === user?.id
  const isTold = !isOwn && !order.customer_is_deleted

  const open = useMutation({
    mutationFn: async () => {
      const { data } = await operationsApi.createDispute({ order_id: order.id, category, subject: subject.trim(), description: description.trim() })
      await sendEvidence(data.id, files, (name, why) => addToast({ type: 'error', title: `Failed to send ${name}`, message: why }))
      return data
    },
    onSuccess: (data) => addToast({
      type: data.discord_channel_id ? 'success' : 'warning', title: isTold ? `Dispute opened for ${customer}` : 'Dispute opened',
      message: data.discord_channel_id ? undefined : `Its Discord ticket could not be opened${isTold ? ', so write to them' : ''}.`,
    }),
    // The API waits for Discord before it answers, so the dispute can be open when the answer is lost. Its files go after it
    onError: (error: unknown) => addToast(cameNoAnswer(error) ? {
      type: 'error', title: 'It may be open already',
      message: `No answer came. If the button says See the Dispute now, it is open${files.length > 0 ? ', and you have to add your files there' : ''}. If not, try again.`,
    } : { type: 'error', title: 'Failed to open the dispute', message: apiReason(error, 'Look at the order before you try again.') }),
    onSettled: async (_data, error) => {
      for (const queryKey of [QUERY_KEYS.disputes(), QUERY_KEYS.disputeStats]) queryClient.invalidateQueries({ queryKey })
      await queryClient.invalidateQueries({ queryKey: ['order', order.id] })
      // Somebody can have opened one meanwhile. What was written stays only if there is still none
      const now = queryClient.getQueryData<{ data: Order }>(['order', order.id])
      if (!error || now?.data.open_dispute_id) onDone()
    },
  })

  function choose(chosen: File[]) {
    if (files.length + chosen.length > MAX_EVIDENCE_FILES) addToast({ type: 'error', title: `A dispute takes ${MAX_EVIDENCE_FILES} files at most` })
    setFiles([...files, ...chosen].slice(0, MAX_EVIDENCE_FILES))
  }

  const missing = [!category && 'Category', subject.trim().length < SUBJECT_AT_LEAST && 'Subject', description.trim().length < DESCRIPTION_AT_LEAST && 'Description']

  return (
    <div className="card p-4 sm:p-6">
      <BlockTitle>Open a Dispute</BlockTitle>
      <p className="text-sm text-gray-300 mb-4 break-words">
        {isOwn ? 'This is your own order, so the dispute is yours: it is in My Disputes too.'
          : order.customer_is_deleted ? 'The account of the customer was deleted, so they are not told.'
            : `${customer} is told. They read everything you write here in My Disputes, and can add pictures or files.`}
        {' '}The dispute also gets a Discord ticket for {isOwn ? 'you, ' : order.customer_is_deleted ? '' : 'them, '}the boosters of the order and the admins.
      </p>
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault()
          if (!missing.some(Boolean)) open.mutate()
        }}
      >
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <Field label="Category" required>
            {(control) => (
              <select {...control} value={category} onChange={(e) => setCategory(e.target.value)} className="select w-full" required>
                <option value="">Choose the category</option>
                {Object.entries(DISPUTE_CATEGORIES).map(([value, name]) => <option key={value} value={value}>{name}</option>)}
              </select>
            )}
          </Field>
          <Field label="Subject" required hint={`At least ${SUBJECT_AT_LEAST} characters.`}>
            {(control) => <input {...control} type="text" value={subject} onChange={(e) => setSubject(e.target.value)} maxLength={200} className="input w-full" required />}
          </Field>
        </div>
        <Field label="Description" required hint={`At least ${DESCRIPTION_AT_LEAST} characters.`}>
          {(control) => <textarea {...control} value={description} onChange={(e) => setDescription(e.target.value)} maxLength={5000} rows={4} className="input w-full" required />}
        </Field>
        <Field label="Evidence" optional hint={`JPG, PNG, GIF, WebP or PDF. ${MAX_EVIDENCE_FILES} files at most, up to 10 MB each.`}>
          {(control) => <AddFiles {...control} onChoose={choose}>Add Files</AddFiles>}
        </Field>
        {files.length > 0 && (
          <ul aria-label="Evidence" className="space-y-1">
            {files.map((file, i) => (
              <li key={`${file.name}-${i}`} className="flex items-center justify-between gap-2 text-sm bg-midnight-deep rounded-lg pl-3">
                <span className="min-w-0 break-words">{file.name}</span>
                <button
                  type="button" aria-label={`Remove ${file.name}`} onClick={() => setFiles(files.filter((_, n) => n !== i))}
                  className="w-11 h-11 shrink-0 flex items-center justify-center rounded text-gray-400 hover:text-white"
                >
                  <X size={16} />
                </button>
              </li>
            ))}
          </ul>
        )}
        <StillToChoose names={missing} />
        <div className="flex gap-2">
          <button type="button" onClick={onClose} className="btn-secondary text-sm">Cancel</button>
          <button type="submit" disabled={open.isPending || missing.some(Boolean)} className="btn-primary text-sm">{open.isPending ? 'Opening...' : 'Open Dispute'}</button>
        </div>
      </form>
    </div>
  )
}
