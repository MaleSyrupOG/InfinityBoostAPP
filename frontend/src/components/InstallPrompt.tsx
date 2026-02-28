import { useState, useEffect } from 'react'

interface BeforeInstallPromptEvent extends Event {
  prompt: () => Promise<void>
  userChoice: Promise<{ outcome: 'accepted' | 'dismissed' }>
}

const DISMISS_KEY = 'pwa-install-dismissed'
const DISMISS_DAYS = 7

function isDismissed(): boolean {
  const dismissed = localStorage.getItem(DISMISS_KEY)
  if (!dismissed) return false
  const daysSince = (Date.now() - new Date(dismissed).getTime()) / (1000 * 60 * 60 * 24)
  if (daysSince >= DISMISS_DAYS) {
    localStorage.removeItem(DISMISS_KEY)
    return false
  }
  return true
}

export function InstallPrompt() {
  const [deferredPrompt, setDeferredPrompt] = useState<BeforeInstallPromptEvent | null>(null)
  const [showPrompt, setShowPrompt] = useState(false)
  const [isIOS, setIsIOS] = useState(false)

  useEffect(() => {
    const isIOSDevice = /iPad|iPhone|iPod/.test(navigator.userAgent) && !(window as { MSStream?: unknown }).MSStream
    const isInStandaloneMode = window.matchMedia('(display-mode: standalone)').matches

    if (isIOSDevice && !isInStandaloneMode && !isDismissed()) {
      setIsIOS(true)
      setTimeout(() => setShowPrompt(true), 2000)
    }

    const handleBeforeInstallPrompt = (e: Event) => {
      e.preventDefault()
      setDeferredPrompt(e as BeforeInstallPromptEvent)

      if (!isDismissed()) {
        setTimeout(() => setShowPrompt(true), 2000)
      }
    }

    window.addEventListener('beforeinstallprompt', handleBeforeInstallPrompt)

    return () => {
      window.removeEventListener('beforeinstallprompt', handleBeforeInstallPrompt)
    }
  }, [])

  const handleInstall = async () => {
    if (!deferredPrompt) return

    deferredPrompt.prompt()
    const { outcome } = await deferredPrompt.userChoice

    if (outcome === 'accepted') {
      setDeferredPrompt(null)
      setShowPrompt(false)
    }
  }

  const handleDismiss = () => {
    setShowPrompt(false)
    localStorage.setItem(DISMISS_KEY, new Date().toISOString())
  }

  if (!showPrompt) return null

  return (
    <div
      className={`fixed bottom-4 right-4 z-50 transition-all duration-300 ${
        showPrompt ? 'opacity-100 translate-y-0' : 'opacity-0 translate-y-4'
      }`}
    >
      <div className="bg-[#1a1a2e] border border-wow-gold/20 rounded-lg shadow-lg flex items-center gap-3 pl-3 pr-2 py-2 max-w-xs">
        <div className="w-8 h-8 bg-wow-gold/10 rounded-md flex items-center justify-center flex-shrink-0">
          <svg className="w-4 h-4 text-wow-gold" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-4l-4 4m0 0l-4-4m4 4V4" />
          </svg>
        </div>

        <div className="flex-1 min-w-0">
          {isIOS ? (
            <p className="text-xs text-gray-300">
              Tap share, then <span className="text-wow-gold">"Add to Home"</span>
            </p>
          ) : (
            <p className="text-xs text-gray-300">
              <span className="text-wow-gold">Install app</span> for quick access
            </p>
          )}
        </div>

        {!isIOS && (
          <button
            onClick={handleInstall}
            className="px-2.5 py-1 bg-wow-gold text-black text-xs font-medium rounded hover:bg-wow-gold/90 transition-colors flex-shrink-0"
            aria-label="Install Infinity Boost app"
          >
            Install
          </button>
        )}

        <button
          onClick={handleDismiss}
          className="p-1 text-gray-500 hover:text-gray-300 transition-colors flex-shrink-0"
          aria-label="Dismiss install prompt"
        >
          <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
          </svg>
        </button>
      </div>
    </div>
  )
}
