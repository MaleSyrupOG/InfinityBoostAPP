import { useState, useEffect } from 'react'
import { utcDate as deadline } from '../../../utils/format'

export { deadline }

const isOver = (until: string | null | undefined) => !!until && deadline(until).getTime() < Date.now()

/** If a time ran out, from the second that it does. */
export function useIsOver(until: string | null | undefined): boolean {
  const [over, setOver] = useState(() => isOver(until))
  useEffect(() => {
    setOver(isOver(until))
    if (!until) return
    const timer = setInterval(() => setOver(isOver(until)), 1000)
    return () => clearInterval(timer)
  }, [until])
  return over
}

const two = (number: number) => String(number).padStart(2, '0')

/** "4:05", and "1:59:59" from an hour on: "119:59" reads as hours and minutes. */
function clock(left: number): string {
  const all = Math.floor(left / 1000), hours = Math.floor(all / 3600), minutes = Math.floor(all / 60) % 60, seconds = two(all % 60)
  return hours ? `${hours}:${two(minutes)}:${seconds}` : `${minutes}:${seconds}`
}

export default function RollCountdown({ endTime, onEnd }: { endTime: string; onEnd?: () => void }) {
  const [timeLeft, setTimeLeft] = useState('')

  useEffect(() => {
    const updateTimer = () => {
      const left = deadline(endTime).getTime() - Date.now()
      setTimeLeft(left > 0 ? clock(left) : 'Ended')
      if (left <= 0) onEnd?.()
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

/** How long a roll is open, in its row and in its order. */
export function RollTimeLeft({ endTime }: { endTime: string }) {
  return useIsOver(endTime) ? <span>The roll has ended.</span> : <span>Time left: <RollCountdown endTime={endTime} /></span>
}
