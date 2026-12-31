import { Paperclip } from 'lucide-react'
import { EVIDENCE_TYPES, whyNotEvidence } from '../../utils/evidence'
import { useToast } from './shared'

interface AddFilesProps {
  children: string
  disabled?: boolean
  /** The ones that can be sent. Of each of the others it says why not. */
  onChoose: (files: File[]) => void
  /** Of its Field, if it has one. */
  id?: string
  'aria-describedby'?: string
}

/** The button that adds pictures and PDFs to a dispute. Its box is out of sight and not hidden: the keyboard goes to it, and the button shows its focus. */
export default function AddFiles({ children, disabled = false, onChoose, ...control }: AddFilesProps) {
  const { addToast } = useToast()
  return (
    <label className={`btn-secondary relative w-fit text-sm inline-flex items-center gap-1.5 has-[:focus-visible]:outline has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-wow-gold ${disabled ? 'opacity-50 cursor-not-allowed' : 'cursor-pointer'}`}>
      <input
        {...control} type="file" multiple accept={EVIDENCE_TYPES.join(',')} disabled={disabled} className="sr-only"
        onChange={(e) => {
          const good = Array.from(e.target.files ?? []).filter((file) => {
            const why = whyNotEvidence(file)
            if (why) addToast({ type: 'error', title: why })
            return !why
          })
          e.target.value = ''
          if (good.length > 0) onChoose(good)
        }}
      />
      <Paperclip size={14} aria-hidden="true" /> {children}
    </label>
  )
}
