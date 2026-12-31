import type { ReactNode } from 'react'
import { Plus } from 'lucide-react'
import PageTitle from '../PageTitle'

/** What opens the form of something new. The form, its button and its notice have the same verb. */
export const CreateButton = ({ children, onClick }: { children: string; onClick: () => void }) => (
  <button type="button" onClick={onClick} className="btn-primary text-sm shrink-0 inline-flex items-center justify-center gap-1.5">
    <Plus size={16} aria-hidden="true" /> {children}
  </button>
)

interface PageHeadProps {
  /** What the page is for, under its title. */
  about?: ReactNode
  /** Its filters. */
  children?: ReactNode
  /** Its main button: at the end of the line, and first and on the whole line on a phone. */
  main?: ReactNode
}

/** How each page of the admins begins: its title, over the cards, and at the other end of the line its filters and its main button. */
export default function PageHead({ about, children, main }: PageHeadProps) {
  return (
    <div className="flex flex-col sm:flex-row sm:flex-wrap sm:items-center justify-between gap-x-6 gap-y-3">
      <div className={about ? 'min-w-0 sm:flex-1 sm:basis-64' : 'shrink-0'}>
        <PageTitle />
        {about && <p className="text-sm text-gray-400 mt-1">{about}</p>}
      </div>
      {(children || main) && (
        <div className="flex flex-col sm:flex-row sm:flex-wrap sm:items-center sm:justify-end sm:ml-auto gap-2 min-w-0">
          {children}
          {main && <div className="flex flex-col max-sm:order-first">{main}</div>}
        </div>
      )}
    </div>
  )
}
