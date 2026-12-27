import { useState, useEffect } from 'react'
import { deadline } from '../pages/booster/shared/RollCountdown'

interface CountdownTimerProps {
  endTime: string
  className?: string
}

function CountdownTimer({ endTime, className = '' }: CountdownTimerProps) {
  const [timeLeft, setTimeLeft] = useState<{ hours: number; minutes: number; seconds: number }>({ hours: 0, minutes: 0, seconds: 0 })

  useEffect(() => {
    const calculateTimeLeft = () => {
      const end = deadline(endTime).getTime()
      const now = Date.now()
      const diff = end - now

      if (diff <= 0) {
        return { hours: 0, minutes: 0, seconds: 0 }
      }

      return {
        hours: Math.floor(diff / (1000 * 60 * 60)),
        minutes: Math.floor((diff % (1000 * 60 * 60)) / (1000 * 60)),
        seconds: Math.floor((diff % (1000 * 60)) / 1000),
      }
    }

    setTimeLeft(calculateTimeLeft())
    const timer = setInterval(() => {
      setTimeLeft(calculateTimeLeft())
    }, 1000)

    return () => clearInterval(timer)
  }, [endTime])

  return (
    <div className={`flex items-center gap-1 font-mono text-lg ${className}`}>
      <div className="bg-black/30 rounded px-2 py-1">
        {String(timeLeft.hours).padStart(2, '0')}
      </div>
      <span>:</span>
      <div className="bg-black/30 rounded px-2 py-1">
        {String(timeLeft.minutes).padStart(2, '0')}
      </div>
      <span>:</span>
      <div className="bg-black/30 rounded px-2 py-1">
        {String(timeLeft.seconds).padStart(2, '0')}
      </div>
    </div>
  )
}

export default CountdownTimer
