import { useState } from 'react'
import type { AxiosError } from 'axios'
import { useAuth } from '../context/AuthContext'

// A page that is not served with https has no randomUUID: its orders go without a name, as before.
const newName = (): string | undefined => crypto.randomUUID?.()

/** After this, a customer who asks for the same again wants another one. */
const KEPT_FOR = 24 * 60 * 60 * 1000

/** What the page reads again before each try. The order that was made can have used it up, and the API does not compare it. */
const READ_AGAIN = [
  'expected_price', 'expected_to_pay', 'referral_code', 'reorder_from_id', 'favorite_id', 'use_affiliate_balance', 'affiliate_balance_amount',
  'use_loyalty_balance', 'loyalty_balance_amount',
]

/** What is asked for, as a number to compare: nothing that the customer wrote stays in the browser. */
function printOf(order: object): number {
  const text = JSON.stringify(order, (field, value) => {
    if (READ_AGAIN.includes(field)) return undefined
    const isObject = value && typeof value === 'object' && !Array.isArray(value)
    return isObject ? Object.fromEntries(Object.entries(value).sort()) : value
  })
  return [...text.toLowerCase()].reduce((print, letter) => (Math.imul(print, 31) + letter.codePointAt(0)!) | 0, 0)
}

// A browser can refuse to keep anything. Then the name lasts as long as the page.
function waiting(key: string, print: number): string | undefined {
  try {
    const kept = JSON.parse(localStorage.getItem(key) ?? '{}')
    return kept.print === print && Date.now() - kept.at < KEPT_FOR ? kept.name : undefined
  } catch {
    return undefined
  }
}

function keep(key: string, name: string | undefined, print?: number) {
  try {
    if (name) localStorage.setItem(key, JSON.stringify({ name, print, at: Date.now() }))
    else localStorage.removeItem(key)
  } catch { /* see waiting */ }
}

/** The name that a page gives to the order it is about to ask for. The answer of the API can be lost: asked again with
 *  the same name, it gives the order that it made and not a second one. So the name only changes when an order was
 *  answered, or for something else to buy (`of`). While the answer is unknown the browser keeps it, for each thing to buy
 *  and each account: the customer can look at something else, or leave the page and come back.
 *
 *  Who changes what they wrote before they press again reads that the first order is there, because its name is the same.
 *  After the page is loaded again that is another order: the name that the browser kept is only for what was asked with it.
 *
 *  Returns how to send an order, with its name. */
export function useOrderId(of: string) {
  const { user } = useAuth()
  const key = `order-asked:${user?.id}:${of}`
  const [next, setNext] = useState(() => ({ key, name: newName(), asked: false }))
  if (next.key !== key) setNext({ key, name: newName(), asked: false })

  return async <T>(order: object, send: (orderId: string | undefined) => Promise<T>): Promise<T> => {
    const print = printOf(order)
    const name = next.asked ? next.name : waiting(key, print) ?? next.name
    keep(key, name, print)
    setNext((now) => (now.key === key ? { key, name, asked: true } : now))
    try {
      const answer = await send(name)
      keep(key, undefined)
      setNext((now) => (now.name === name ? { key, name: newName(), asked: false } : now))
      return answer
    } catch (error) {
      // The API says what happened to the order of this name, and to load the page again for another one. No other refusal
      // says that an earlier one was not made.
      if ((error as AxiosError).response?.status === 409) keep(key, undefined)
      throw error
    }
  }
}
