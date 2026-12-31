import { Link } from 'react-router'
import { useState, useEffect } from 'react'
import { ROUTES } from '../constants/routes'

function HiringBanner() {
  const [isVisible, setIsVisible] = useState(true)
  const [dismissed, setDismissed] = useState(false)

  useEffect(() => {
    // Check if user dismissed the banner in this session
    const wasDismissed = sessionStorage.getItem('hiring-banner-dismissed')
    if (wasDismissed) {
      setDismissed(true)
    }
  }, [])

  const handleDismiss = () => {
    setIsVisible(false)
    sessionStorage.setItem('hiring-banner-dismissed', 'true')
    setTimeout(() => setDismissed(true), 300)
  }

  if (dismissed) return null

  return (
    <div
      className={`relative overflow-hidden rounded-xl mb-6 transition-all duration-300 ${
        isVisible ? 'opacity-100 translate-y-0' : 'opacity-0 -translate-y-4'
      }`}
    >
      {/* Animated gradient background */}
      <div className="absolute inset-0 bg-gradient-to-r from-purple-600 via-blue-600 to-purple-600 bg-[length:200%_100%] animate-gradient" />

      {/* Sparkle overlay */}
      <div className="absolute inset-0 opacity-30">
        <div className="absolute top-2 left-[10%] w-1 h-1 bg-white rounded-full animate-ping" />
        <div className="absolute top-4 left-[30%] w-1.5 h-1.5 bg-white rounded-full animate-ping" style={{ animationDelay: '0.5s' }} />
        <div className="absolute bottom-3 left-[50%] w-1 h-1 bg-white rounded-full animate-ping" style={{ animationDelay: '1s' }} />
        <div className="absolute top-3 right-[20%] w-1 h-1 bg-white rounded-full animate-ping" style={{ animationDelay: '1.5s' }} />
        <div className="absolute bottom-2 right-[35%] w-1.5 h-1.5 bg-white rounded-full animate-ping" style={{ animationDelay: '0.7s' }} />
      </div>

      <div className="relative px-4 py-4 sm:py-5">
        <div className="flex flex-col sm:flex-row items-center justify-between gap-4">
          {/* Content */}
          <div className="flex items-center gap-4 text-center sm:text-left">
            <div className="hidden sm:flex items-center justify-center w-12 h-12 bg-white/20 rounded-full">
              <span className="text-2xl">🚀</span>
            </div>
            <div>
              <h3 className="text-lg sm:text-xl font-bold text-white flex items-center justify-center sm:justify-start gap-2">
                <span className="sm:hidden">🚀</span>
                We're Hiring!
                <span className="bg-yellow-400 text-yellow-900 text-xs font-bold px-2 py-0.5 rounded-full uppercase">
                  New
                </span>
              </h3>
              <p className="text-white/80 text-sm sm:text-base">
                Join our team as a <strong>Booster</strong> or <strong>Advertiser</strong> and start earning gold today!
              </p>
            </div>
          </div>

          {/* CTA Buttons */}
          <div className="flex items-center gap-3">
            <Link
              to={ROUTES.joinAs('booster')}
              className="bg-white text-purple-700 font-bold px-4 py-2 rounded-lg hover:bg-gray-100 transition-colors text-sm whitespace-nowrap"
            >
              Become Booster
            </Link>
            <Link
              to={ROUTES.joinAs('advertiser')}
              className="bg-white/20 text-white font-bold px-4 py-2 rounded-lg hover:bg-white/30 transition-colors text-sm whitespace-nowrap border border-white/30"
            >
              Become Advertiser
            </Link>
          </div>
        </div>

        {/* Dismiss button */}
        <button
          onClick={handleDismiss}
          className="absolute top-2 right-2 bg-black/20 hover:bg-black/40 text-white/80 hover:text-white rounded-full p-1.5 transition-all duration-200 backdrop-blur-sm"
          aria-label="Dismiss"
        >
          <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
          </svg>
        </button>
      </div>

      <style>{`
        @keyframes gradient {
          0% { background-position: 0% 50%; }
          50% { background-position: 100% 50%; }
          100% { background-position: 0% 50%; }
        }
        .animate-gradient {
          animation: gradient 3s ease infinite;
        }
      `}</style>
    </div>
  )
}

export default HiringBanner
