import { focusManager, hashKey, matchQuery, partialMatchKey, type Query, type QueryClient, type QueryKey } from '@tanstack/react-query'

/** Messages about the same change arrive together: wait for all of them. */
const MERGE_MS = 100
/** The API counts requests per address: a busy moment must not become a burst of them. */
const MIN_GAP_MS = 2000
/** What is of everybody reaches all the open pages at the same moment, and one server answers all of them: each page waits up to this, by chance. */
const SHARED_MS = 1500
/** The same when all of them come back after a restart of the server, and each one reads everything that it shows. */
const MISSED_MS = 5000

/**
 * Refreshes what live messages say has changed. What is of whoever looks shows at once, and what is of everybody a moment later. The
 * messages that follow within MIN_GAP_MS share the next refresh, where each query is fetched once. Behind another tab it waits
 * until somebody looks.
 */
export function createLiveRefresh<Key extends QueryKey>(client: QueryClient) {
  const turn = (longest: number) => ({ longest, keys: new Map<string, Key>(), lastRun: -Infinity, timer: undefined as ReturnType<typeof setTimeout> | undefined })
  const own = turn(0), shared = turn(SHARED_MS), missed = turn(MISSED_MS), turns = [own, shared, missed]
  type Turn = typeof own
  let later: Key[] = []
  let stopWatching: (() => void) | undefined

  const named = (keys: Key[]) => (query: Query) => keys.some(queryKey => matchQuery({ queryKey }, query))

  const run = (going: Turn[]) => {
    for (const one of going) {
      clearTimeout(one.timer)
      one.timer = undefined
    }
    if (!focusManager.isFocused()) {
      stopWatching ??= focusManager.subscribe((isSeen) => {
        if (!isSeen) return
        stopWatching?.()
        stopWatching = undefined
        run(turns)
      })
      return
    }
    const keys = going.flatMap(({ keys }) => [...keys.values()])
    // Also what the others were going to read: it is the same query
    for (const one of turns) for (const [name, key] of one.keys) if (keys.some(read => partialMatchKey(key, read))) one.keys.delete(name)
    // What is not on the screen asks for nothing, and nobody has to wait because of it
    if (client.getQueryCache().findAll({ type: 'active', predicate: named(keys) }).length) for (const one of going) one.lastRun = performance.now()
    if (going.includes(own) && later.length) {
      const again = later
      later = []
      add(own, again)
    }
    // An answer that is on its way can be from before the message, and then it does not count
    void client.invalidateQueries({ predicate: named(keys) })
  }

  const add = (one: Turn, keys: readonly Key[]) => {
    for (const key of keys) one.keys.set(hashKey(key), key)
    const last = one === own ? own.lastRun : Math.max(...turns.map(({ lastRun }) => lastRun))
    one.timer ??= setTimeout(() => run([one]), Math.max(MERGE_MS, Math.random() * one.longest, last + MIN_GAP_MS - performance.now()))
  }

  return {
    refresh: (...keys: Key[]) => add(own, keys),
    /** For what every open page hears at the same moment. */
    refreshShared: (...keys: Key[]) => add(shared, keys),
    /** For what nobody knows if it changed, because the live connection was lost. */
    refreshMissed: (...keys: readonly Key[]) => add(missed, keys),
    /** For what the server announces before it saves it: the first answer may still be the old one. */
    refreshTwice(...keys: Key[]) {
      later.push(...keys)
      add(own, keys)
    },
    /** The page closes. What was still waiting is read by the next one that shows it. */
    stop() {
      stopWatching?.()
      stopWatching = undefined
      const keys = turns.flatMap(one => [...one.keys.values()])
      for (const one of turns) {
        clearTimeout(one.timer)
        one.timer = undefined
        one.keys.clear()
      }
      void client.invalidateQueries({ predicate: named(keys), refetchType: 'none' })
    },
  }
}
