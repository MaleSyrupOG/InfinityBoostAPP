import { useState, useEffect } from 'react'
import { utcDate as deadline } from '../../../utils/format'

export { deadline }

export default function RollCountdown({ endTime, onEnd }: { endTime: string; onEnd?: () => void }) {
  const [timeLeft, setTimeLeft] = useState('')

  useEffect(() => {
    const updateTimer = () => {
      const end = deadline(endTime).getTime()
      const now = Date.now()
      const diff = end - now

      if (diff <= 0) {
        setTimeLeft('Ended')
        onEnd?.()
        return
      }

      const minutes = Math.floor(diff / 60000)
      const seconds = Math.floor((diff % 60000) / 1000)
      setTimeLeft(`${minutes}:${seconds.toString().padStart(2, '0')}`)
    }

    updateTimer()
    const interval = setInterval(updateTimer, 1000)
    return () => clearInterval(interval)
  }, [endTime, onEnd])

  return (
    <span className={`font-mono font-bold ${timeLeft === 'Ended' ? 'text-red-400' : 'text-wow-gold'}`}>
      {timeLeft}
    </span>
  )
}
