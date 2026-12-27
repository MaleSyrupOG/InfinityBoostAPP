export const WOW_CLASSES = [
  'Warrior', 'Paladin', 'Hunter', 'Rogue', 'Priest', 'Death Knight',
  'Shaman', 'Mage', 'Warlock', 'Druid', 'Monk', 'Demon Hunter', 'Evoker',
] as const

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
