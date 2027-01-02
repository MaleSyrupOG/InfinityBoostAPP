/** What the customer wrote in the notes of an order, without who booked it: the form of a booking writes that by itself, also when nobody asked for
 *  anything. Discord leaves it out too (what_they_wrote in bot/cogs/orders.py). The page of the order of an admin has all of it. */
export const whatTheyWrote = (notes: string | null | undefined): string =>
  (notes ?? '').replace(/^\[Booked by (?:an admin|advertiser: .*)\]\n?/m, '').trim()
