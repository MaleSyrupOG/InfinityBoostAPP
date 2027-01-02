import { GAME_ROLES } from './wow-constants'

/** The limit of the API, the leader included. */
export const MAX_BOOSTERS = 40

/** Who does a service or an order. Without roles any combination is valid. */
export interface Team {
  boosters: number
  roles: Record<string, number> | null
}

export const SOLO: Team = { boosters: 1, roles: null }

/** "1 Tank, 2 Healer": the number of each role that is needed, in the order of every other list of roles. */
export function rolesText(roles: Record<string, number> | null | undefined): string {
  return GAME_ROLES.filter(({ value }) => roles?.[value]).map(({ value, label }) => `${roles![value]} ${label}`).join(', ')
}

/** What a run or a team still needs: "2 Healer, 1 Tank". Empty if nobody fixed the roles, or they are complete. */
export const rolesMissing = (roles: { role: string; filled: number; needed: number | null }[]): string =>
  rolesText(Object.fromEntries(roles.map(({ role, filled, needed }) => [role, Math.max(0, (needed ?? 0) - filled)])))

export function rolesTotal(roles: Team['roles']): number {
  return Object.values(roles ?? {}).reduce((sum, places) => sum + places, 0)
}

/** What the API would answer, before asking it. Null if the team can be saved. */
export function teamProblem({ boosters, roles }: Team): string | null {
  if (!Number.isInteger(boosters) || boosters < 1 || boosters > MAX_BOOSTERS) {
    return `The boosters needed go from 1 to ${MAX_BOOSTERS}`
  }
  if (boosters > 1 && roles && rolesTotal(roles) !== boosters) {
    return `The roles have to add up to ${boosters} boosters, the leader included`
  }
  return null
}

/** One booster plays what they want: the form keeps their roles only until it is saved. */
export function teamToSave(team: Team): Team {
  return team.boosters > 1 ? team : SOLO
}

export function sameTeam(a: Team, b: Team): boolean {
  return a.boosters === b.boosters && GAME_ROLES.every(({ value }) => (a.roles?.[value] ?? 0) === (b.roles?.[value] ?? 0))
}
