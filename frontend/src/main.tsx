import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter } from 'react-router'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { ReactLenis } from '@studio-freight/react-lenis'
import { Toaster } from 'sonner'
import App from './App'
import { AuthProvider } from './context/AuthContext'
import './index.css'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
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
            <App />
            <Toaster theme="dark" position="bottom-right" toastOptions={{
              className: 'bg-midnight-deep border border-midnight-purple/30 text-white shadow-xl',
              style: {
                backdropFilter: 'blur(8px)',
                backgroundColor: 'rgba(15, 10, 26, 0.8)',
              }
            }} />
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
      .register('/sw.js')
      .catch(() => {
        // Service worker registration failed silently
      })
  })
}
