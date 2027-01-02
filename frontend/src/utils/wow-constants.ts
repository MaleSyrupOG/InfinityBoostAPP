/** How a class or a specialization is read, from its key: "death_knight". The list of them is in hooks/useClasses.ts. */
export const nameOfKey = (key: string): string =>
  key.split('_').map((word) => word.charAt(0).toUpperCase() + word.slice(1)).join(' ')

/** What somebody plays in a run, by the names and in the order that Discord shows too. */
export const GAME_ROLES = [
  { value: 'tank', label: 'Tank' },
  { value: 'healer', label: 'Healer' },
  { value: 'mdps', label: 'Melee DPS' },
  { value: 'rdps', label: 'Ranged DPS' },
] as const

export type GameRole = typeof GAME_ROLES[number]['value']

export const GAME_ROLE_LABELS: Record<string, string> = Object.fromEntries(
  GAME_ROLES.map(({ value, label }) => [value, label])
)
