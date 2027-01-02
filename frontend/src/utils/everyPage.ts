interface OnePage<T> {
  rows: T[]
  /** How many there are in all the pages, if the API says it. */
  total?: number
}

const TRIES = 3

/** Every row of a list that the API gives in pages of `size`, in its order and each one once. One page that fails is all of it that fails, so
 *  that nobody takes a part for the whole.
 *
 *  A list that grows meanwhile moves some rows to the next page, where they come again. One that gets shorter moves some to a page that was read
 *  already: its total says it, and it is read from the beginning. It is not known of a list without a total, nor if as many come as leave. */
export async function everyPage<T extends { id: string }>(size: number, ask: (page: number) => Promise<OnePage<T>>): Promise<T[]> {
  for (let left = TRIES; left > 0; left--) {
    const found = await readOnce(size, ask)
    if (found) return found
  }
  throw new Error('The list got shorter each time that it was read')
}

/** Null: it got shorter meanwhile. */
async function readOnce<T extends { id: string }>(size: number, ask: (page: number) => Promise<OnePage<T>>): Promise<T[] | null> {
  const found = new Map<string, T>()
  for (let page = 1, before = 0; ; page++) {
    const { rows, total } = await ask(page)
    if (total !== undefined && total < before) return null
    const had = found.size
    for (const row of rows) found.set(row.id, row)
    // Without a total, a page with nothing new is the end: it could go on for ever
    if (rows.length < size || (total === undefined ? found.size === had : page * size >= total)) return [...found.values()]
    before = total ?? 0
  }
}
