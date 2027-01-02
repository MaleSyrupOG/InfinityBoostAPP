import { useId, type ReactNode } from 'react'
import { AlertTriangle } from 'lucide-react'

/** What ties a box to its name, to its hint and to what is wrong with it. It goes on the box as it comes: `<input {...control} />`. */
interface Control {
  id: string
  'aria-describedby'?: string
  'aria-required'?: true
  'aria-invalid'?: true
}

interface FieldProps {
  label: string
  /** It has to be filled in: a red star. */
  required?: boolean
  /** It can stay empty, and the name of the box says so. */
  optional?: boolean
  hint?: ReactNode
  /** The hint asks for something. */
  warn?: boolean
  /** What is wrong with what they wrote. */
  error?: string
  children: (control: Control) => ReactNode
}

/** A box of a form with its name over it. */
export default function Field({ label, required = false, optional = false, hint, warn = false, error, children }: FieldProps) {
  const id = useId()
  const said = [hint && `${id}-hint`, error && `${id}-error`].filter(Boolean).join(' ')
  return (
    <div className="min-w-0">
      <label htmlFor={id} className="block text-sm font-medium mb-1">
        {label}
        {required && <span className="text-red-400" aria-hidden="true"> *</span>}
        {optional && <span className="font-normal text-gray-400"> (optional)</span>}
      </label>
      {children({
        id, 'aria-describedby': said || undefined, 'aria-required': required || undefined, 'aria-invalid': error ? true : undefined,
      })}
      {hint && <p id={`${id}-hint`} className={`text-xs mt-1 ${warn ? 'text-yellow-400' : 'text-gray-400'}`}>{hint}</p>}
      {error && <FieldError id={`${id}-error`}>{error}</FieldError>}
    </div>
  )
}

/** What is wrong with a box, under it. */
export function FieldError({ id, children }: { id: string; children: ReactNode }) {
  return (
    <span id={id} role="alert" className="text-red-400 text-xs mt-1 flex items-center gap-1">
      <AlertTriangle size={12} aria-hidden="true" className="shrink-0" /> {children}
    </span>
  )
}
