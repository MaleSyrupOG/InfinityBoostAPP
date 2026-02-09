/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      fontFamily: {
        display: ['Cinzel', 'Georgia', 'serif'],
        body: ['Inter', 'system-ui', '-apple-system', 'sans-serif'],
      },
      colors: {
        wow: {
          gold: '#FFD100',
          alliance: '#0078FF',
          horde: '#B30000',
          bg: '#080812',
          card: '#0f0e1c',
          accent: '#1e1a3a',
        },
        midnight: {
          void: '#1a0a2e',
          purple: '#6b21a8',
          ethereal: '#a855f7',
          deep: '#0f0a1a',
          blue: '#1e1b4b',
          silver: '#a5b4fc',
          crimson: '#be123c',
          frost: '#93c5fd',
          ember: '#f97316',
        }
      },
      backgroundImage: {
        'midnight-gradient': 'linear-gradient(135deg, #080812 0%, #1a0a2e 50%, #1e1b4b 100%)',
        'midnight-radial': 'radial-gradient(ellipse at top, #1a0a2e 0%, #080812 70%)',
        'void-glow': 'radial-gradient(ellipse at center, #6b21a8 0%, transparent 70%)',
      }
    },
  },
  plugins: [],
}
