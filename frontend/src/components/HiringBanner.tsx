import { useState } from 'react'
import { Rocket, X } from 'lucide-react'
import { Link } from 'react-router'
import { ROUTES } from '../constants/routes'

const CLOSED = 'hiring-banner-dismissed'

/** It asks for people for the team. Whoever closes it does not see it again until they close the browser. */
export default function HiringBanner() {
  const [isClosed, setIsClosed] = useState(() => !!sessionStorage.getItem(CLOSED))
  if (isClosed) return null

  const close = () => {
    sessionStorage.setItem(CLOSED, 'true')
    setIsClosed(true)
  }

  return (
    // The X has the same room at both sides, so what is centred is in the centre of the page
    <section aria-labelledby="hiring" className="relative flex flex-col lg:flex-row items-center justify-between gap-4 rounded-xl border border-midnight-purple/50 bg-gradient-to-r from-midnight-blue to-midnight-void px-12 sm:px-14 py-4 lg:pl-6 mb-6 text-center lg:text-left">
      <div className="min-w-0">
        <h2 id="hiring" className="text-lg sm:text-xl font-bold text-white">
          <Rocket size={20} className="mr-2 inline-block align-[-3px] text-wow-gold" aria-hidden="true" />We're Hiring
        </h2>
        <p className="mt-1 text-sm sm:text-base text-midnight-silver/90 text-balance">Join our team as a booster or as an advertiser, and earn gold.</p>
      </div>
      <div className="flex flex-col sm:flex-row gap-3 shrink-0">
        <Link to={ROUTES.joinAs('booster')} className="btn-primary text-sm">Become a Booster</Link>
        <Link to={ROUTES.joinAs('advertiser')} className="btn-secondary text-sm">Become an Advertiser</Link>
      </div>
      <button type="button" onClick={close} aria-label="Dismiss" className="absolute right-0.5 top-0.5 sm:right-1.5 sm:top-1.5 lg:top-1/2 lg:-translate-y-1/2 flex h-11 w-11 items-center justify-center rounded-lg text-gray-400 hover:bg-white/10 hover:text-white transition-colors">
        <X size={18} aria-hidden="true" />
      </button>
    </section>
  )
}
