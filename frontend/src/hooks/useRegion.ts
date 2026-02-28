import { useSearchParams } from 'react-router'
import { useCallback } from 'react'
import type { Region } from '../types/region'
import { REGIONS } from '../types/region'

const STORAGE_KEY = 'preferred_region'
const DEFAULT_REGION: Region = 'eu'

function isValidRegion(value: string | null): value is Region {
  return value !== null && (REGIONS as string[]).includes(value)
}

function readStoredRegion(): Region {
  try {
    const stored = localStorage.getItem(STORAGE_KEY)
    return isValidRegion(stored) ? stored : DEFAULT_REGION
  } catch {
    return DEFAULT_REGION
  }
}

export function useRegion(): [Region, (region: Region) => void] {
  const [searchParams, setSearchParams] = useSearchParams()

  const urlRegion = searchParams.get('region')
  const region: Region = isValidRegion(urlRegion) ? urlRegion : readStoredRegion()

  const setRegion = useCallback(
    (next: Region) => {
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

  return [region, setRegion]
}
