import { useEffect } from 'react'
import { toast } from 'sonner'

const PURCHASES = [
  'M+ 10 Key Boost',
  'Nerub-ar Palace Heroic',
  'Arena 2v2 1800 Rating',
  'Leveling 70-80 Package',
  'AOTC Boost',
  'Delves Tier 8 Run',
  'M+ 12 Key (Timed)',
  'Honor Grind',
]

const NAMES = [
  'Dar***', 'Sni***', 'Leg***', 'Pro***', 'Cas***', 
  'Kil***', 'Bla***', 'Red***', 'Val***', 'Ven***', 
  'Xx***', 'Zz***', 'Pw***', 'Tox***', 'Mad***',
  'Sh***', 'Dr***', 'Gh***', 'Kri***', 'Mel***'
]

export function useSocialProof() {
  useEffect(() => {
    if (typeof window === 'undefined') return

    const triggerToast = () => {
      const type = Math.random() > 0.5 ? 'purchase' : 'view'
      
      if (type === 'purchase') {
        const item = PURCHASES[Math.floor(Math.random() * PURCHASES.length)]
        const name = NAMES[Math.floor(Math.random() * NAMES.length)]
        toast(`🛡️ ${name} just bought a ${item}!`, {
          duration: 4000,
          position: 'bottom-left',
          className: 'bg-midnight-deep border border-midnight-purple/50 text-white shadow-xl',
          style: {
            backdropFilter: 'blur(8px)',
            backgroundColor: 'rgba(15, 10, 26, 0.85)',
          }
        })
      } else {
        const count = Math.floor(Math.random() * 5) + 2
        toast(`🔥 ${count} people are looking at services right now`, {
          duration: 3000,
          position: 'bottom-left',
          className: 'bg-midnight-deep border border-midnight-purple/50 text-white shadow-xl',
          style: {
            backdropFilter: 'blur(8px)',
            backgroundColor: 'rgba(15, 10, 26, 0.85)',
          }
        })
      }
    }

    const initialTimer = setTimeout(() => {
      triggerToast()
      
      const intervalTimer = setInterval(() => {
        if (Math.random() > 0.3) {
          triggerToast()
        }
      }, 25000)

      return () => clearInterval(intervalTimer)
    }, 6000)

    return () => clearTimeout(initialTimer)
  }, [])
}
