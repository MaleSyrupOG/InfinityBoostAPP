/**
 * Referral tracking hook - captures and stores referral codes from URL parameters
 */
import { useEffect } from 'react'
import { useSearchParams } from 'react-router-dom'

const REFERRAL_STORAGE_KEY = 'infinity_referral_code'
const REFERRAL_EXPIRY_KEY = 'infinity_referral_expiry'
const REFERRAL_EXPIRY_DAYS = 30

/**
 * Get stored referral code if not expired
 */
export function getStoredReferralCode(): string | null {
  const code = localStorage.getItem(REFERRAL_STORAGE_KEY)
  const expiry = localStorage.getItem(REFERRAL_EXPIRY_KEY)

  if (!code || !expiry) {
    return null
  }

  // Check if expired
  if (new Date().getTime() > parseInt(expiry)) {
    clearStoredReferralCode()
    return null
  }

  return code
}

/**
 * Store a referral code with expiration
 */
export function storeReferralCode(code: string): void {
  const expiryTime = new Date().getTime() + (REFERRAL_EXPIRY_DAYS * 24 * 60 * 60 * 1000)
  localStorage.setItem(REFERRAL_STORAGE_KEY, code.toUpperCase())
  localStorage.setItem(REFERRAL_EXPIRY_KEY, expiryTime.toString())
  console.log(`[Referral] Stored referral code: ${code.toUpperCase()} (expires in ${REFERRAL_EXPIRY_DAYS} days)`)
}

/**
 * Clear stored referral code
 */
export function clearStoredReferralCode(): void {
  localStorage.removeItem(REFERRAL_STORAGE_KEY)
  localStorage.removeItem(REFERRAL_EXPIRY_KEY)
}

/**
 * Hook that automatically captures referral codes from URL
 * Usage: Call useReferralCapture() in your App or Layout component
 */
export function useReferralCapture(): void {
  const [searchParams, setSearchParams] = useSearchParams()

  useEffect(() => {
    const refCode = searchParams.get('ref')

    if (refCode) {
      // Store the referral code
      storeReferralCode(refCode)

      // Remove ref from URL to clean it up (optional)
      const newParams = new URLSearchParams(searchParams)
      newParams.delete('ref')
      setSearchParams(newParams, { replace: true })
    }
  }, [searchParams, setSearchParams])
}

export default useReferralCapture
