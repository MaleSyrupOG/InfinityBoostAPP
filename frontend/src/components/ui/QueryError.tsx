interface QueryErrorProps {
  /** The error a query failed with. Its HTTP status decides the message. */
  error: unknown
  onRetry: () => void
  /** What failed to load, as it reads after "We couldn't load": "your orders", "the audit log". */
  what: string
  /** True while a retry is in flight. */
  retrying?: boolean
}

function httpStatus(error: unknown): number | undefined {
  return (error as { response?: { status?: number } } | null)?.response?.status
}

/** A failed load is not an empty list: say what failed and, when it can help, offer to retry. */
export default function QueryError({ error, onRetry, what, retrying = false }: QueryErrorProps) {
  // Retrying cannot grant a permission, so a 403 gets no button.
  const forbidden = httpStatus(error) === 403

  return (
    <div role="alert" className="rounded-xl border border-red-500/30 bg-red-500/5 p-6 text-center">
      <p className="text-red-400 mb-2">
        {forbidden ? `You don't have permission to view ${what}.` : `We couldn't load ${what}.`}
      </p>
      {!forbidden && (
        <button
          type="button"
          onClick={onRetry}
          disabled={retrying}
          className="text-sm text-wow-gold hover:underline disabled:opacity-60 disabled:no-underline"
        >
          {retrying ? 'Trying again…' : 'Try again'}
        </button>
      )}
    </div>
  )
}
