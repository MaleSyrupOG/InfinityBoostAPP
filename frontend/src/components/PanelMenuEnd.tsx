import { BookOpen, LogOut, Settings } from 'lucide-react'
import { Link, useNavigate } from 'react-router'
import { useAuth } from '../context/AuthContext'

const ITEM = 'flex items-center gap-3 w-full px-5 py-2.5 text-sm text-gray-400 hover:text-white hover:bg-wow-accent/50 transition-colors'

/** The end of the menu of a panel on a phone. On a computer all of this is under the name of whoever is signed in. */
export default function PanelMenuEnd({ onClose, onStartGuide }: { onClose: () => void; onStartGuide?: () => void }) {
  const { logout } = useAuth()
  const navigate = useNavigate()

  return (
    <div className="shrink-0 border-t border-wow-accent/30 py-2">
      <Link to="/settings" onClick={onClose} className={ITEM}><Settings size={18} /> Settings</Link>
      {onStartGuide && (
        <button type="button" onClick={() => { onClose(); onStartGuide() }} className={ITEM}><BookOpen size={18} /> Help & Guide</button>
      )}
      <button type="button" onClick={() => { logout(); navigate('/') }} className={`${ITEM} text-red-400 hover:text-red-300`}>
        <LogOut size={18} /> Logout
      </button>
    </div>
  )
}
