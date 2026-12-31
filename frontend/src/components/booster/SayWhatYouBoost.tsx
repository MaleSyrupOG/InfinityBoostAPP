import { useState } from 'react'
import { Link } from 'react-router'
import { toast } from 'sonner'
import { ROUTES } from '../../constants/routes'
import { useAuth } from '../../context/AuthContext'
import { ABOUT_SPECIALTIES, authApi } from '../../services/api'
import { hasRole } from '../../services/api/auth'

/** Asks a booster who has never said what they boost, in the first page of their panel. Any answer ends it, also that they do not say it. */
export default function SayWhatYouBoost({ className = '' }: { className?: string }) {
  const { user, refreshUser } = useAuth()
  const [isSaving, setIsSaving] = useState(false)
  if (!hasRole(user, 'booster') || user?.said_specialties !== null) return null

  const sayNone = async () => {
    setIsSaving(true)
    try {
      await authApi.saySpecialties([])
      await refreshUser()
    } catch {
      toast.error('Your answer could not be saved. Please try again.')
    }
    setIsSaving(false)
  }

  return (
    <section aria-labelledby="say-what-you-boost" className={`card p-4 ${className}`}>
      <h2 id="say-what-you-boost" className="text-lg sm:text-xl font-bold">Say What You Boost</h2>
      <p className="mt-1 text-sm text-gray-400">{ABOUT_SPECIALTIES}</p>
      <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2">
        <Link to={`${ROUTES.settings}#specialties`} className="btn-primary text-sm">Choose</Link>
        <button type="button" onClick={sayNone} disabled={isSaving} className="min-h-[44px] text-sm text-gray-400 hover:text-white transition-colors disabled:opacity-50">
          I would rather not say it
        </button>
      </div>
    </section>
  )
}
