import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { SEO } from '../components/SEO'
import { ROUTES } from '../constants/routes'

interface NotFoundProps {
  /** What does not exist, as it reads before "Not Found". */
  what?: string
  /** Of something that is there, and that nobody can have any more. */
  title?: string
  /** What may have happened. */
  children?: ReactNode
  /** Where there are others. */
  others?: { to: string; label: string }
}

/** The look of all that does not exist: a page, a service, a bundle, a booster, a run or an order. */
export default function NotFound({
  what = 'Page', title, children = 'The address may be mistyped, or the page may have moved.', others = { to: ROUTES.services, label: 'Browse Services' },
}: NotFoundProps) {
  return (
    <div className="mx-auto max-w-xl px-4 py-24 text-center">
      <SEO title={title ?? `${what} Not Found`} description={title ? 'It is not there any more.' : `This ${what.toLowerCase()} does not exist.`} keywords="not found" noIndex />
      {!title && <p className="text-sm font-semibold text-wow-gold">404</p>}
      <h1 className="mt-2 text-3xl sm:text-4xl font-bold">{title ?? `${what} Not Found`}</h1>
      <p className="mt-4 text-gray-400 text-balance">{children}</p>
      <div className="mt-8 flex flex-col-reverse sm:flex-row sm:justify-center gap-3">
        <Link to={ROUTES.home} className="btn-secondary">Back to Home</Link>
        <Link to={others.to} className="btn-primary">{others.label}</Link>
      </div>
    </div>
  )
}
