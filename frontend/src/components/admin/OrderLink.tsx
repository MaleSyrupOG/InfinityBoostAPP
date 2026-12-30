import { Fragment } from 'react'
import { Link } from 'react-router'
import { useAuth } from '../../context/AuthContext'
import { ROUTES } from '../../constants/routes'
import { hasPermission } from '../../services/api/auth'
import type { PaidOrder } from '../../services/api/payments'

interface OrderLinkProps {
  number: string
  id: string | null | undefined
  /** The seats of a raid run are paid at once: its number opens the run. */
  run?: number | null
}

/** The number of an order in a list of the panel. It opens the order for who can see it, and the others read it. */
export default function OrderLink({ number, id, run }: OrderLinkProps) {
  const { user } = useAuth()
  const to = run ? ROUTES.adminRaidRun(run) : id && ROUTES.adminOrderDetail(id)
  if (!to || !hasPermission(user, 'MANAGE_ORDERS')) return <span className="font-mono whitespace-nowrap">{number}</span>
  // The row where it is can open something else
  return <Link to={to} onClick={(event) => event.stopPropagation()} className="font-mono whitespace-nowrap text-wow-gold hover:underline">{number}</Link>
}

/** What a payout pays. One from before it had to name its orders was made by hand. */
export function PaidOrders({ orders }: { orders: PaidOrder[] }) {
  if (!orders.length) return <>Manual payout</>
  return orders.map(({ order_number, order_id, run_number }, at) => (
    <Fragment key={order_number}>{at > 0 && ', '}<OrderLink number={order_number} id={order_id} run={run_number} /></Fragment>
  ))
}
