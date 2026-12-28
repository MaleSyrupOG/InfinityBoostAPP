import { useState } from 'react'

// A page that is not served with https has no randomUUID: its orders go without a name, as before.
const newName = (): string | undefined => crypto.randomUUID?.()

/** The name that a page gives to the order it is about to ask for. The answer of the API can be lost: asked again with
 *  the same name, it gives the order that it made and not a second one. So the name only changes when an order was
 *  answered (`orderMade`), or for something else to buy (`of`). */
export function useOrderId(of?: string) {
  const [next, setNext] = useState(() => ({ of, name: newName() }))
  if (next.of !== of) setNext({ of, name: newName() })
  return { orderId: next.name, orderMade: () => setNext({ of, name: newName() }) }
}
