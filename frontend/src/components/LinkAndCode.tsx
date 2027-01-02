import { Copy, Link } from 'lucide-react'
import { copy } from '../utils/copy'

const BOX = 'min-w-0 flex-1 rounded-lg border border-midnight-purple/30 bg-midnight-deep px-4 py-2.5 text-wow-gold break-all'
const ROW = 'flex flex-col sm:flex-row gap-2 sm:items-center'
const BUTTON = 'inline-flex items-center justify-center gap-2 whitespace-nowrap sm:w-40'

/** What somebody gives to the people that they bring: a link, and the code that is in it. */
export default function LinkAndCode({ link, code }: { link: string; code: string }) {
  return (
    <div className="space-y-3">
      <div className={ROW}>
        <code className={`${BOX} text-sm`}>{link}</code>
        <button type="button" className={`btn-primary ${BUTTON}`} onClick={() => copy('Link', link)}><Link size={16} aria-hidden="true" /> Copy Link</button>
      </div>
      <div className={ROW}>
        <code className={`${BOX} font-bold tracking-wider`}>{code}</code>
        <button type="button" className={`btn-secondary ${BUTTON}`} onClick={() => copy('Code', code)}><Copy size={16} aria-hidden="true" /> Copy Code</button>
      </div>
    </div>
  )
}
