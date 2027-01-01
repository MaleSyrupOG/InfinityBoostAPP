import { api } from './client'

export const authApi = {
  generateOAuthState: () =>
    api.post<{ state: string }>('/auth/oauth-state'),
  discordCallback: (code: string, redirectUri: string, state?: string) =>
    api.post('/auth/discord', null, { params: { code, redirect_uri: redirectUri, state } }),
  getMe: () => api.get<User>('/auth/me'),
  // An email or a Battle.net tag that is null is taken off, and one that is not sent stays.
  updateMe: (data: { battle_tag?: string | null; email?: string | null; email_order_updates?: boolean; wow_roles?: string[] }) =>
    api.patch('/auth/me', data),
  /** What a booster says that they boost: all of it, or none if they do not say it. */
  saySpecialties: (specialties: string[]) => api.put<{ specialties: string[] }>('/booster/specialties', { specialties }),
  /** `token`: the one of the session that ends. It is sent by hand, because the page has forgotten it when the request goes.
   *  `pushEndpoint`: where this browser gets the notices, if it does. */
  logout: (token: string | null, refreshToken?: string, pushEndpoint?: string) =>
    api.post('/auth/logout', { refresh_token: refreshToken, push_endpoint: pushEndpoint }, token ? { headers: { Authorization: `Bearer ${token}` } } : undefined),
  /** Every session of theirs, also this one. */
  logoutEverywhere: () => api.post('/auth/logout-everywhere'),
}

export interface User {
  id: string
  discord_id: string
  discord_username: string
  discord_avatar: string | null
  battle_tag: string | null
  email: string | null
  role: 'customer' | 'booster' | 'advertiser' | 'admin'
  roles: string[] | null
  is_available: boolean
  is_banned: boolean
  ban_reason: string | null
  is_guild_member: boolean
  discord_roles: string | null  // JSON array of Discord role IDs for multi-role access
  referral_code: string | null
  advertiser_tier: 'bronze' | 'silver' | 'gold' | 'platinum' | 'diamond'
  total_advertised_gold: number
  total_completed: number
  average_rating: number | null
  email_order_updates?: boolean
  wow_roles?: string[] | null
  /** What they boost. None of them: they do not say it. Null: nobody has asked them yet. */
  said_specialties?: string[] | null
  admin_permissions?: string[] | null
  /** They have every permission, and nothing in `admin_permissions` says it. */
  is_owner?: boolean
  /** This website. Without an owner, what only they do waits until whoever runs the server names one. */
  has_owner?: boolean
  has_seen_walkthrough?: boolean
  /** Only in the list of the admins. Null: they are no affiliate. `owes`: of commissions that were taken back after they had spent them. */
  affiliate?: { balance: number; owes: number } | null
  created_at: string
  updated_at: string
}

export function hasRole(user: User | null, role: string): boolean {
  if (!user) return false
  return (user.roles || []).includes(role)
}

export function hasPermission(user: User | null, permission: string): boolean {
  if (!user || !hasRole(user, 'admin')) return false
  return user.is_owner === true || (user.admin_permissions || []).includes(permission)
}
