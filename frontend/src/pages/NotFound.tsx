import { Link } from 'react-router'
import { SEO } from '../components/SEO'

export default function NotFound() {
  return (
    <div className="mx-auto max-w-xl px-4 py-24 text-center">
      <SEO title="Page not found" description="This page does not exist." keywords="not found" noIndex />
      <p className="text-sm font-semibold text-wow-gold">404</p>
      <h1 className="mt-2 text-3xl font-bold">Page not found</h1>
      <p className="mt-4 text-gray-400">
        The address may be mistyped, or the page may have moved.
      </p>
      <div className="mt-8 flex flex-wrap justify-center gap-3">
        <Link to="/" className="btn-primary">Back to home</Link>
        <Link to="/services" className="btn-secondary">Browse services</Link>
      </div>
    </div>
  )
}
