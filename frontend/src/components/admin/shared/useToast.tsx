import { Link } from 'react-router'
import { toast } from 'sonner'
import { fieldReasons } from '../../../utils/apiError'

export interface Toast {
  type: 'success' | 'error' | 'warning'
  title: string
  message?: string
  /** What comes after it. */
  link?: { to: string; text: string }
}

/** What went wrong comes with its reason, and there is time to read it. */
const SHOWN_FOR: Partial<Record<Toast['type'], number>> = { warning: 6000, error: 8000 }

/** The API refuses with a text, or with one reason for each field with a wrong value, which nobody can read as it comes. */
function inWords(message: unknown): string | undefined {
  if (message == null || typeof message === 'string') return message ?? undefined
  return Array.isArray(message) ? fieldReasons(message) : JSON.stringify(message)
}

const addToast = ({ type, title, message, link }: Toast) => {
  const reason = inWords(message)
  const id = toast[type](title, {
    // Toaster is inside of the router (main.tsx)
    description: link ? (
      <>
        {reason}
        <Link to={link.to} onClick={() => toast.dismiss(id)} className="flex w-fit items-center min-h-[44px] sm:min-h-0 sm:mt-1 underline hover:text-white">
          {link.text}
        </Link>
      </>
    ) : reason,
    duration: link ? SHOWN_FOR.error : SHOWN_FOR[type],  // the time to press it
  })
}

/** The notices of the admins, which are the ones of everybody (main.tsx). */
export const useToast = () => NOTICES
const NOTICES = { addToast }
