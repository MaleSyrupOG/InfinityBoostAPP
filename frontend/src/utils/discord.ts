/** The ID of somebody in Discord, as the API checks it. */
export const DISCORD_ID = /^\d{17,20}$/

export function parseDiscordRoles(rolesJson: string | null | undefined): string[] {
  if (!rolesJson) return [];
  try {
    const parsed = JSON.parse(rolesJson);
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}
