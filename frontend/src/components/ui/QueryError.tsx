import type { ReactNode } from 'react'

interface QueryErrorProps {
  /** The error a query failed with. Its HTTP status decides the message. */
  error: unknown
  onRetry: () => void
  /** What failed to load, as it reads after "We couldn't load": "your orders", "the audit log". */
  what: string
  /** True while a retry is in flight. */
  retrying?: boolean
  /** What else there is to say, before the button. */
  children?: ReactNode
}

function httpStatus(error: unknown): number | undefined {
  return (error as { response?: { status?: number } } | null)?.response?.status
}

/** A failed load is not an empty list: say what failed and, when it can help, offer to retry. */
export default function QueryError({ error, onRetry, what, retrying = false, children }: QueryErrorProps) {
  // Retrying cannot grant a permission, so a 403 gets no button.
  const forbidden = httpStatus(error) === 403

  return (
    <div role="alert" className="rounded-xl border border-red-500/30 bg-red-500/5 p-6 text-center">
      <p className="text-red-400 mb-2">
        {forbidden ? `You don't have permission to view ${what}.` : `We couldn't load ${what}.`}
      </p>
      {children}
      {!forbidden && (
        <button
          type="button"
          onClick={onRetry}
          disabled={retrying}
          className="text-sm px-3 max-md:min-h-[44px] text-wow-gold hover:underline disabled:opacity-60 disabled:no-underline"
        >
          {retrying ? 'Trying again...' : 'Try again'}
        </button>
      )}
    </div>
  )
}

/** What the message above needs of a query. */
export interface Loading {
  /** With nothing to show. When a refresh fails, what was read before stays. */
  isLoadingError: boolean
  error: unknown
  isFetching: boolean
  refetch: () => unknown
}

/** The same, from the query that failed. */
export function FailedQuery({ query, what }: { query: Loading; what: string }) {
  return <QueryError error={query.error} onRetry={() => query.refetch()} what={what} retrying={query.isFetching} />
}
