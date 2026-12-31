import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { SEO } from '../components/SEO'
import { ROUTES } from '../constants/routes'

interface NotFoundProps {
  /** What does not exist, as it reads before "not found". */
  what?: string
  /** What may have happened. */
  children?: ReactNode
  /** Where there are others. */
  others?: { to: string; label: string }
}

/** The look of all that does not exist: a page, a service, a bundle, a booster or an order. */
export default function NotFound({
  what = 'Page', children = 'The address may be mistyped, or the page may have moved.', others = { to: ROUTES.services, label: 'Browse services' },
}: NotFoundProps) {
  return (
    <div className="mx-auto max-w-xl px-4 py-24 text-center">
      <SEO title={`${what} not found`} description={`This ${what.toLowerCase()} does not exist.`} keywords="not found" noIndex />
      <p className="text-sm font-semibold text-wow-gold">404</p>
      <h1 className="mt-2 text-3xl font-bold">{what} not found</h1>
      <p className="mt-4 text-gray-400">{children}</p>
      <div className="mt-8 flex flex-wrap justify-center gap-3">
        <Link to={ROUTES.home} className="btn-primary">Back to home</Link>
        <Link to={others.to} className="btn-secondary">{others.label}</Link>
      </div>
    </div>
  )
}
