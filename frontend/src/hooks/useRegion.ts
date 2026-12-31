import { useSearchParams } from 'react-router'
import { useCallback, useEffect, useState } from 'react'
import type { Region } from '../types/region'
import { REGIONS } from '../types/region'

const STORAGE_KEY = 'preferred_region'
const DEFAULT_REGION: Region = 'eu'

function isValidRegion(value: string | null): value is Region {
  return value !== null && (REGIONS as string[]).includes(value)
}

function readStoredRegion(): Region | null {
  try {
    const stored = localStorage.getItem(STORAGE_KEY)
    return isValidRegion(stored) ? stored : null
  } catch {
    return null
  }
}

/** The region whose prices are shown, how to change it, and the one that they said. That one is null for who has not said any: the prices are
 *  the ones of Europe then, and an order asks for it. */
export function useRegion(): [Region, (region: Region) => void, Region | null] {
  const [searchParams, setSearchParams] = useSearchParams()

  const urlRegion = searchParams.get('region')
  const saidBefore = () => (isValidRegion(urlRegion) ? urlRegion : readStoredRegion())
  const [said, setSaid] = useState(saidBefore)
  useEffect(() => setSaid(saidBefore()), [urlRegion]) // eslint-disable-line react-hooks/exhaustive-deps

  const setRegion = useCallback(
    (next: Region) => {
      setSaid(next)  // the address changes a moment later, and the button that was pressed cannot wait for it
      try {
        localStorage.setItem(STORAGE_KEY, next)
      } catch {
        // localStorage unavailable — ignore
      }
      setSearchParams((prev) => {
        const params = new URLSearchParams(prev)
        if (next !== DEFAULT_REGION) {
          params.set('region', next)
        } else {
          params.delete('region')
        }
        return params
      })
    },
    [setSearchParams],
  )

  return [said ?? DEFAULT_REGION, setRegion, said]
}
