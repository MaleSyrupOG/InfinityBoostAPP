/** Why the API refused something: a text, or a list with one reason for each field with a wrong value.
 *  Never show `detail` as it comes: a list of objects breaks the page. */
export function apiReason(error: unknown, fallback: string): string {
  const detail = (error as { response?: { data?: { detail?: unknown } } } | null)?.response?.data?.detail
  const reasons = Array.isArray(detail)
    ? detail.map((field: { msg?: unknown }) => String(field?.msg ?? '').replace(/^Value error, /, '')).filter(Boolean).join('. ')
    : detail
  return typeof reasons === 'string' && reasons ? reasons : fallback
}
