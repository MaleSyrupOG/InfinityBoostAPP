import { useLocation } from 'react-router'
import { pageName } from '../utils/panels'
import { SEO } from './SEO'

/** The title of a page of a panel, there and in the tab of the browser: the name that it has in the menu. */
export default function PageTitle({ className = '' }: { className?: string }) {
  const name = pageName(useLocation().pathname)
  if (!name) return null
  return (
    <>
      <SEO title={name} description={`${name}, in your panel.`} keywords="" noIndex />
      <h1 className={`text-xl sm:text-2xl font-bold ${className}`}>{name}</h1>
    </>
  )
}
