import { useSyncExternalStore } from 'react'

const phone = window.matchMedia('(max-width: 767px)')  // under `md`

const subscribe = (onChange: () => void) => {
  phone.addEventListener('change', onChange)
  return () => phone.removeEventListener('change', onChange)
}

/** The screen is as narrow as the one of a phone. For what is another thing there: what only looks different has the classes of Tailwind. */
export const useIsPhone = (): boolean => useSyncExternalStore(subscribe, () => phone.matches)
