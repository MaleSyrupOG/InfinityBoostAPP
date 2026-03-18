import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter } from 'react-router'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { ReactLenis } from 'lenis/react'
import { Toaster } from 'sonner'
import App from './App'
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
            <App />
            <Toaster theme="dark" position="bottom-right" toastOptions={{
              className: 'bg-midnight-deep border border-midnight-purple/30 text-white shadow-xl',
              style: {
                backdropFilter: 'blur(8px)',
                backgroundColor: 'rgba(15, 10, 26, 0.8)',
              }
            }} />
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
        // When a new SW is found and activates, reload to pick up the new assets
        registration.addEventListener('updatefound', () => {
          const newWorker = registration.installing
          if (!newWorker) return
          newWorker.addEventListener('statechange', () => {
            if (newWorker.state === 'activated' && navigator.serviceWorker.controller) {
              window.location.reload()
            }
          })
        })
      })
      .catch((err) => {
        console.warn('SW registration failed:', err)
      })
  })
}
