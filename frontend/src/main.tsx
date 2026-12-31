import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter } from 'react-router'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { ReactLenis } from 'lenis/react'
import { MotionConfig } from 'framer-motion'
import { Toaster } from 'sonner'
import App from './App'
import ErrorBoundary from './components/ErrorBoundary'
import { AuthProvider } from './context/AuthContext'
import '@fontsource-variable/cinzel/wght.css'
import '@fontsource-variable/inter/wght.css'
import './index.css'

const localDemo = import.meta.env.VITE_LOCAL_DEMO === 'true'

// Pop-ups leave the header free: the bar of the local demo moves it down. On a phone they are as wide
// as the screen, so they also leave free the buttons at the end of a panel and the install prompts. From a tablet on
// that panel is at the right, where they are.
const belowHeader = localDemo ? 120 : 80
const abovePhoneButtons = 120, aboveButtons = 96

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: (failureCount, error: any) => {
        // Never retry on 429 (rate limited) or 4xx client errors
        const status = error?.response?.status ?? error?.status
        if (status === 429 || (status >= 400 && status < 500)) return false
        return failureCount < 1
      },
      refetchOnWindowFocus: false,
    },
  },
})

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    {localDemo && (
      <div className="local-banner relative z-50 flex h-10 items-center justify-center gap-2 bg-amber-300 text-black text-xs sm:text-sm font-semibold">
        <span>Local · Simulated Discord</span>
        <a className="rounded bg-black/85 px-3 py-1 text-white hover:bg-black" href="/api/local/profiles">
          Switch profile
        </a>
      </div>
    )}
    <ReactLenis root>
      <QueryClientProvider client={queryClient}>
        <BrowserRouter>
          <AuthProvider>
            <ErrorBoundary>
            {/* framer-motion does not read the rule of index.css for who asks their device for less movement */}
            <MotionConfig reducedMotion="user">
            <App />
            </MotionConfig>
            <Toaster theme="dark" position="bottom-right" closeButton offset={{ top: belowHeader, bottom: aboveButtons }}
              mobileOffset={{ top: belowHeader, bottom: abovePhoneButtons }} style={{ fontFamily: 'var(--font-body)' }} toastOptions={{
              className: 'bg-midnight-deep border border-midnight-purple/30 text-white shadow-xl',
              closeButtonAriaLabel: 'Dismiss notification',
              classNames: {
                success: '[&_[data-icon]]:text-green-400', warning: '[&_[data-icon]]:text-yellow-400', error: '[&_[data-icon]]:text-red-400',
                // Room for a finger, on the side that the edge of the screen leaves
                closeButton: 'max-md:before:absolute max-md:before:-inset-y-[13px] max-md:before:-left-2.5 max-md:before:-right-4',
              },
              style: {
                backdropFilter: 'blur(8px)',
                backgroundColor: 'rgba(15, 10, 26, 0.8)',
              }
            }} />
          </ErrorBoundary>
          </AuthProvider>
        </BrowserRouter>
      </QueryClientProvider>
    </ReactLenis>
  </React.StrictMode>,
)

// Register service worker for PWA
if ('serviceWorker' in navigator && import.meta.env.PROD && !localDemo) {
  window.addEventListener('load', () => {
    navigator.serviceWorker
      .register('/sw.js', { updateViaCache: 'none' })
      .then((registration) => {
        // When a new SW is found and activates, prompt user to reload (don't force it)
        registration.addEventListener('updatefound', () => {
          const newWorker = registration.installing
          if (!newWorker) return
          newWorker.addEventListener('statechange', () => {
            if (newWorker.state === 'activated' && navigator.serviceWorker.controller) {
              // Show a non-blocking notification instead of forcing a reload
              const banner = document.createElement('div')
              const inner = document.createElement('div')
              Object.assign(inner.style, {
                position: 'fixed', bottom: '20px', left: '50%', transform: 'translateX(-50%)',
                zIndex: '99999', background: 'rgba(15,10,26,0.95)',
                border: '1px solid rgba(139,92,246,0.3)', borderRadius: '12px',
                padding: '12px 20px', display: 'flex', alignItems: 'center', gap: '12px',
                color: '#fff', fontFamily: 'inherit',
                backdropFilter: 'blur(8px)', boxShadow: '0 4px 20px rgba(0,0,0,0.5)',
              })
              const span = document.createElement('span')
              span.textContent = 'A new version is available'
              const button = document.createElement('button')
              button.textContent = 'Reload'
              Object.assign(button.style, {
                background: '#8b5cf6', color: '#fff', border: 'none',
                padding: '6px 16px', borderRadius: '8px', cursor: 'pointer', fontSize: '14px',
              })
              button.addEventListener('click', () => window.location.reload())
              inner.appendChild(span)
              inner.appendChild(button)
              banner.appendChild(inner)
              document.body.appendChild(banner)
            }
          })
        })
      })
      .catch((err) => {
        console.warn('SW registration failed:', err)
      })
  })
}
