import { readFileSync } from 'node:fs'
import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'
import { VitePWA } from 'vite-plugin-pwa'
import { withTheApi } from './serveHeaders'
import { DOMAIN, siteOf, withItsAddress } from './site'

// The invitation to the Discord server, for the pages and for index.html: the one of the bot and the e-mails, that never expires
const DISCORD_INVITE_URL = 'https://discord.gg/sNNhdhGRXB'

export default defineConfig(({ mode }) => ({
  define: {
    'import.meta.env.VITE_DISCORD_INVITE_URL': JSON.stringify(
      loadEnv(mode, '.', 'VITE_DISCORD_INVITE_URL').VITE_DISCORD_INVITE_URL || DISCORD_INVITE_URL,
    ),
    // For the pages and for index.html. It is no setting: it comes from the ones that there are
    'import.meta.env.SITE_URL': JSON.stringify(siteOf(loadEnv(mode, '.', 'VITE_'))),
  },
  plugins: [
    react(),
    {
      // The headers of the static server, beside the pages that it serves (Dockerfile), and what tells the search engines where the pages are
      name: 'serve-headers',
      apply: 'build',
      generateBundle() {
        const env = loadEnv(mode, '.', 'VITE_')
        this.emitFile({ type: 'asset', fileName: 'serve.json', source: withTheApi(readFileSync('serve.json', 'utf8'), env) })
        for (const fileName of ['robots.txt', 'sitemap.xml']) {
          this.emitFile({ type: 'asset', fileName, source: withItsAddress(readFileSync(`public/${fileName}`, 'utf8'), env) })
        }
      },
    },
    VitePWA({
      injectRegister: false,
      strategies: 'injectManifest',
      srcDir: 'src',
      filename: 'sw.js',
      manifest: false,
      injectManifest: {
        globPatterns: ['**/*.{js,css,html,svg,png,ico,webp,woff,woff2}'],
        maximumFileSizeToCacheInBytes: 3 * 1024 * 1024,
      },
    })
  ],
  server: {
    port: 3000,
    allowedHosts: ['.ngrok-free.app', DOMAIN, `.${DOMAIN}`],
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
        manualChunks(id) {
          if (id.includes('node_modules')) {
            if (id.includes('react-dom') || id.includes('react-router') || id.includes('/react/')) {
              return 'vendor-react'
            }
            if (id.includes('axios') || id.includes('@tanstack/react-query')) {
              return 'vendor-utils'
            }
            // Recharts is large (~380KB minified, ~113KB gzipped) and only
            // used by admin/booster analytics dashboards. Splitting it out
            // means non-analytics users never download it.
            if (id.includes('recharts') || id.includes('d3-')) {
              return 'vendor-charts'
            }
          }
        },
      },
    },
    // 250KB warns on the recharts/d3 chunk which is unavoidable; bumped to
    // 400KB so we still get warnings for accidental bloat in other chunks.
    chunkSizeWarningLimit: 400,
    // Use esbuild for minification (Vite default)
    minify: 'esbuild',
  },
}))
