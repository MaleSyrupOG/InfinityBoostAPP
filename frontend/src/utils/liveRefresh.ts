import { matchQuery, type QueryClient, type QueryKey } from '@tanstack/react-query'

/** Messages about the same change arrive together: wait for all of them. */
const MERGE_MS = 100
/** The API counts requests per address: a busy moment must not become a burst of them. */
const MIN_GAP_MS = 2000

/**
 * Refreshes what live messages say has changed. The first message shows at once; the ones that
 * follow within MIN_GAP_MS share the next refresh, where each query is fetched once.
 */
export function createLiveRefresh(client: QueryClient) {
  let pending: QueryKey[] = []
  let later: QueryKey[] = []
  let timer: ReturnType<typeof setTimeout> | undefined
  let lastRun = -Infinity

  const run = () => {
    timer = undefined
    lastRun = performance.now()
    const keys = pending
    pending = later
    later = []
    if (pending.length) schedule()
    void client.invalidateQueries({
      predicate: query => keys.some(queryKey => matchQuery({ queryKey }, query)),
    })
  }

  const schedule = () => {
    timer ??= setTimeout(run, Math.max(MERGE_MS, lastRun + MIN_GAP_MS - performance.now()))
  }

  const refresh = (...keys: QueryKey[]) => {
    pending.push(...keys)
    schedule()
  }

  return {
    refresh,
    /** For what the server announces before it saves it: the first answer may still be the old one. */
    refreshTwice(...keys: QueryKey[]) {
      later.push(...keys)
      refresh(...keys)
    },
    stop() {
      clearTimeout(timer)
      timer = undefined
    },
  }
}
