import { useEffect, useRef } from 'react'
import { useNavigate } from 'react-router'
import { toast } from 'sonner'
import { ROUTES } from '../constants/routes'

/** Takes a customer to the page of the order that they have just made, whatever they bought: it says what they do now. */
export function useGoToOrder() {
  const navigate = useNavigate()
  const isHere = useRef(true)
  useEffect(() => {
    isHere.current = true
    return () => { isHere.current = false }
  }, [])

  return (orderNumber: string) => {
    const go = () => navigate(ROUTES.order(orderNumber))
    // The answer can come late, when what asked for it is gone and they do something else: they are told and not taken away from it
    toast.success(`Order ${orderNumber} created`, isHere.current ? undefined : { action: { label: 'See it', onClick: go } })
    if (isHere.current) go()
  }
}
