import { useEffect, useRef } from 'react'
import { toast } from 'sonner'
import { ordersApi } from '../services/api'

interface RecentPurchase {
  name: string
  service: string
}

const TOAST_STYLE = {
  duration: 4000,
  position: 'bottom-left' as const,
  className: 'bg-midnight-deep border border-midnight-purple/50 text-white shadow-xl',
  style: {
    backdropFilter: 'blur(8px)',
    backgroundColor: 'rgba(15, 10, 26, 0.85)',
  },
}

export function useSocialProof() {
  const purchasesRef = useRef<RecentPurchase[]>([])
  const indexRef = useRef(0)

  useEffect(() => {
    if (typeof window === 'undefined') return

    let intervalTimer: ReturnType<typeof setInterval> | undefined

    ordersApi.getRecentPurchases()
      .then((res) => {
        purchasesRef.current = res.data || []
        indexRef.current = 0
      })
      .catch(() => {
        // Silently fail — no social proof if API is down
      })

    const triggerToast = () => {
      const purchases = purchasesRef.current
      if (purchases.length === 0) return

      const purchase = purchases[indexRef.current % purchases.length]
      indexRef.current++

      const name = (purchase.name || 'Someone').slice(0, 30)
      const service = (purchase.service || 'a boost').slice(0, 60)
      toast(`\u{1F6E1}\uFE0F ${name} just bought a ${service}!`, TOAST_STYLE)
    }

    const initialTimer = setTimeout(() => {
      triggerToast()

      intervalTimer = setInterval(() => {
        if (Math.random() > 0.3) {
          triggerToast()
        }
      }, 25000)
    }, 6000)

    return () => {
      clearTimeout(initialTimer)
      if (intervalTimer) clearInterval(intervalTimer)
    }
  }, [])
}
