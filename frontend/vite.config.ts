import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 3000,
    allowedHosts: ['.ngrok-free.app', 'infinityboost.me', '.infinityboost.me'],
    proxy: {
      '/api': {
        target: 'http://backend:8000',
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, '')
      }
    }
  },
  build: {
    // Code splitting configuration for optimal bundle sizes
    rollupOptions: {
      output: {
        manualChunks: {
          // Vendor chunks - split large dependencies
          'vendor-react': ['react', 'react-dom', 'react-router'],
          'vendor-utils': ['axios', '@tanstack/react-query'],
          // Feature chunks - split by feature area
          'admin': [
            './src/components/admin/AdminLayout.tsx',
          ],
          'booster': [
            './src/pages/BoosterDashboard.tsx',
          ],
          'customer': [
            './src/pages/Dashboard.tsx',
            './src/pages/OrderLookup.tsx',
          ],
          'marketing': [
            './src/pages/Bundles.tsx',
            './src/pages/Affiliate.tsx',
          ],
        },
      },
    },
    // Increase chunk size warning limit
    chunkSizeWarningLimit: 500,
    // Use esbuild for minification (Vite default)
    minify: 'esbuild',
  },
})
