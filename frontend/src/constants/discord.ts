/**
 * Discord-related constants centralized for easy updates.
 */
export const DISCORD_INVITE_URL = import.meta.env.VITE_LOCAL_DEMO === 'true'
  ? '/api/local/profiles' : import.meta.env.VITE_DISCORD_INVITE_URL;
