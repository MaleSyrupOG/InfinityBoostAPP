import { useEffect, useRef, useState } from 'react'
import { BookOpen } from 'lucide-react'
import { Link, useLocation, useNavigate } from 'react-router'
import { useAuth } from '../context/AuthContext'
import { ROUTES } from '../constants/routes'
import { otherPanels } from '../utils/panels'
import Avatar from './Avatar'

const ITEM = 'flex items-center w-full px-4 py-2 text-sm text-midnight-silver/80 hover:bg-midnight-purple/20 hover:text-wow-gold'

interface PersonMenuProps {
  /** In a panel, the others that they can open. The website has them in its own menu. */
  inPanel?: boolean
  onStartGuide?: () => void
  /** Of their name, which has to leave room for what is next to it. */
  nameClassName?: string
}

/** What somebody who is signed in has under their name, on the website and in the panels. On a phone it is in the menu of each one. */
export default function PersonMenu({ inPanel = false, onStartGuide, nameClassName = '' }: PersonMenuProps) {
  const { user, logout } = useAuth()
  const { pathname } = useLocation()
  const navigate = useNavigate()
  const [isOpen, setIsOpen] = useState(false)
  const menuRef = useRef<HTMLDivElement>(null)
  const close = () => setIsOpen(false)

  // Close it when clicking outside
  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(event.target as Node)) setIsOpen(false)
    }
    document.addEventListener('mousedown', handleClickOutside)
    return () => document.removeEventListener('mousedown', handleClickOutside)
  }, [])

  return (
    <div className="relative min-w-0" ref={menuRef}>
      <button
        onClick={() => setIsOpen(!isOpen)}
        aria-expanded={isOpen}
        className="flex max-w-full items-center space-x-2 hover:opacity-80 transition-opacity"
      >
        <Avatar src={user?.discord_avatar} name={user?.discord_username} className="w-8 h-8 text-sm ring-2 ring-midnight-purple/50" />
        <span className={`text-sm truncate ${nameClassName}`}>{user?.discord_username}</span>
        <svg className={`w-4 h-4 shrink-0 transition-transform ${isOpen ? 'rotate-180' : ''}`} fill="none" stroke="currentColor" viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
        </svg>
      </button>

      {isOpen && (
        <div className="absolute right-0 mt-2 w-52 bg-wow-card border border-midnight-purple/30 rounded-lg shadow-xl py-2 z-50">
          <Link to={ROUTES.dashboard} onClick={close} className={ITEM}><span className="mr-2" aria-hidden="true">📦</span> My Orders</Link>
          <Link to={ROUTES.lookup} onClick={close} className={ITEM}><span className="mr-2" aria-hidden="true">🔍</span> Order Lookup</Link>
          <Link to={ROUTES.disputes} onClick={close} className={ITEM}><span className="mr-2" aria-hidden="true">🎫</span> Disputes</Link>
          <Link to={ROUTES.settings} onClick={close} className={ITEM}><span className="mr-2" aria-hidden="true">⚙️</span> Settings</Link>
          {onStartGuide && (
            <button onClick={() => { close(); onStartGuide() }} className={ITEM}><BookOpen size={14} className="mr-2" /> Help & Guide</button>
          )}
          {inPanel && otherPanels(user, pathname).map(({ name, home }) => (
            <Link key={home} to={home} onClick={close} className={ITEM}><span className="mr-2" aria-hidden="true">↔️</span> {name}</Link>
          ))}
          <div className="border-t border-midnight-purple/30 my-2" />
          <button onClick={() => { close(); logout(); navigate('/') }} className="flex items-center w-full px-4 py-2 text-sm text-red-400 hover:bg-red-500/10">
            <span className="mr-2" aria-hidden="true">🚪</span> Logout
          </button>
        </div>
      )}
    </div>
  )
}
