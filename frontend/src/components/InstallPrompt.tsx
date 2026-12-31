import { useState, useEffect } from 'react'
import { Download, X } from 'lucide-react'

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

  // At the left: the arrow of the long pages, which goes back up, is at the right
  return (
    <div
      className={`fixed bottom-4 left-4 z-50 transition-all duration-300 ${
        showPrompt ? 'opacity-100 translate-y-0' : 'opacity-0 translate-y-4'
      }`}
    >
      <div className="bg-[#1a1a2e] border border-wow-gold/20 rounded-lg shadow-lg flex items-center gap-2 pl-3 max-w-[min(20rem,calc(100vw-5.5rem))]">
        <div className="w-8 h-8 bg-wow-gold/10 rounded-md flex items-center justify-center flex-shrink-0">
          <Download size={16} className="text-wow-gold" aria-hidden="true" />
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
            className="px-3 min-h-[36px] max-md:min-h-[44px] bg-wow-gold text-black text-xs font-medium rounded hover:bg-wow-gold/90 transition-colors flex-shrink-0"
            aria-label="Install Infinity Boost app"
          >
            Install
          </button>
        )}

        <button
          onClick={handleDismiss}
          className="flex h-11 w-11 items-center justify-center text-gray-400 hover:text-white transition-colors flex-shrink-0"
          aria-label="Dismiss install prompt"
        >
          <X size={16} aria-hidden="true" />
        </button>
      </div>
    </div>
  )
}
