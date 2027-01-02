import { useRef } from 'react'
import type { RunCrew } from '../../services/api'
import { show } from '../../hooks/useInPlace'
import RunReport from './RunReport'
import StartRun from './StartRun'

/** Who has come and, once it started, how it went: the second is in the place of the first. Whoever starts it reads it from its beginning, and
 *  not from where the button was, under everybody who goes. */
export default function RunNight({ crew, number }: { crew: RunCrew; number: string }) {
  const place = useRef<HTMLDivElement>(null)
  const goOn = () => {
    if (!place.current) return
    place.current.focus({ preventScroll: true })
    show(place.current)
  }
  return (
    <div ref={place} tabIndex={-1} className="empty:hidden scroll-my-4 outline-none">
      {crew.can_manage && crew.run.status === 'scheduled' && <StartRun crew={crew} number={number} onStarted={goOn} />}
      <RunReport crew={crew} number={number} />
    </div>
  )
}
