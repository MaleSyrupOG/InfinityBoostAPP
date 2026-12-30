import { Link } from 'react-router'
import { ROUTES } from '../constants/routes'

interface OrderNumberProps {
  number: string
  className?: string
  /** False: whoever reads it cannot open the order, as who boosted in a raid run. */
  opens?: boolean
}

/** The number of an order, which opens its page, for whoever is in it. The lists of the admins have OrderLink. */
export default function OrderNumber({ number, className = '', opens = true }: OrderNumberProps) {
  if (!opens) return <span className={`font-mono whitespace-nowrap ${className}`}>{number}</span>
  // The row where it is can open something else
  return (
    <Link to={ROUTES.order(number)} onClick={(event) => event.stopPropagation()} className={`font-mono whitespace-nowrap text-wow-gold hover:underline ${className}`}>
      {number}
    </Link>
  )
}
