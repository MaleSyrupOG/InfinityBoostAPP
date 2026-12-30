import { useQuery } from '@tanstack/react-query'
import { useMatch } from 'react-router'
import { ordersApi } from '../services/api'

/** What to call the page of an order of the admins: its number, and "Order" until it is read. Undefined: it is not the page of one.
 *  Its address has the inner code, and the page itself asks for the order: this only looks at what it got. */
export function useOpenOrder(): string | undefined {
  const id = useMatch('/admin/orders/:id')?.params.id
  const { data } = useQuery({ queryKey: ['order', id], queryFn: () => ordersApi.get(id!), enabled: false })
  return id && (data?.data.order_number ?? 'Order')
}
