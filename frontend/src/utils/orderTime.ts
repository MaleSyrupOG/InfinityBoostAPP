// Order timestamps from the API are stored as UTC without an offset.
export function formatUtcTime(value: string): string {
  return value.slice(0, 16).replace('T', ' ') + ' UTC'
}
