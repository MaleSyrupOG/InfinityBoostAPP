import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter } from 'react-router'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { ReactLenis } from 'lenis/react'
import { Toaster } from 'sonner'
import App from './App'
import ErrorBoundary from './components/ErrorBoundary'
import { AuthProvider } from './context/AuthContext'
import { GameProvider } from './context/GameContext'
import './index.css'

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
    <ReactLenis root>
      <QueryClientProvider client={queryClient}>
        <BrowserRouter>
          <AuthProvider>
            <GameProvider>
            <ErrorBoundary>
            <App />
            <Toaster theme="dark" position="bottom-right" toastOptions={{
              className: 'bg-midnight-deep border border-midnight-purple/30 text-white shadow-xl',
              style: {
                backdropFilter: 'blur(8px)',
                backgroundColor: 'rgba(15, 10, 26, 0.8)',
              }
            }} />
          </ErrorBoundary>
          </GameProvider>
          </AuthProvider>
        </BrowserRouter>
      </QueryClientProvider>
    </ReactLenis>
  </React.StrictMode>,
)

// Register service worker for PWA
if ('serviceWorker' in navigator && import.meta.env.PROD) {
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
              banner.innerHTML = `
                <div style="position:fixed;bottom:20px;left:50%;transform:translateX(-50%);z-index:99999;
                  background:rgba(15,10,26,0.95);border:1px solid rgba(139,92,246,0.3);border-radius:12px;
                  padding:12px 20px;display:flex;align-items:center;gap:12px;color:#fff;font-family:inherit;
                  backdrop-filter:blur(8px);box-shadow:0 4px 20px rgba(0,0,0,0.5);">
                  <span>A new version is available</span>
                  <button onclick="window.location.reload()" style="background:#8b5cf6;color:#fff;
                    border:none;padding:6px 16px;border-radius:8px;cursor:pointer;font-size:14px;">
                    Reload
                  </button>
                </div>`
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
