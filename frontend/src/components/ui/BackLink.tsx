import { Link } from 'react-router'

/** The way back, over a page: the name of the one that it goes to. */
export default function BackLink({ to, children }: { to: string; children: string }) {
  return <Link to={to} className="text-sm text-gray-400 hover:text-wow-gold transition-colors min-h-[44px] inline-flex items-center">← {children}</Link>
}
