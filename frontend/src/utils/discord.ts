export function parseDiscordRoles(rolesJson: string | null | undefined): string[] {
  if (!rolesJson) return [];
  try {
    const parsed = JSON.parse(rolesJson);
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}
