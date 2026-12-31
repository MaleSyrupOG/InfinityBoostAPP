import { useState, useEffect } from 'react'
import { counted, utcDate } from '../utils/format'

/** How long a sale still lasts: "3 days 04:05:06". */
export default function CountdownTimer({ endTime, className = '' }: { endTime: string; className?: string }) {
  const [now, setNow] = useState(Date.now)
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [])

  const left = Math.max(0, Math.floor((utcDate(endTime).getTime() - now) / 1000))
  const days = Math.floor(left / 86_400)
  const clock = [Math.floor(left / 3600) % 24, Math.floor(left / 60) % 60, left % 60].map((part) => String(part).padStart(2, '0')).join(':')
  return (
    <span role="timer" className={`inline-flex items-baseline gap-2 font-bold ${className}`}>
      {days > 0 && <span>{counted(days, 'day')}</span>}
      <span className="rounded bg-black/30 px-2 py-1 font-mono">{clock}</span>
    </span>
  )
}
