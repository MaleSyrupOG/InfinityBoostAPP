/** What the owner can let an admin do, with the name that the panel shows and the API says (backend/app/permissions.py). */
export const PERMISSIONS: Record<string, string> = {
  MANAGE_ORDERS: 'Manage Orders',
  MANAGE_PAYMENTS: 'Manage Payments',
  MANAGE_USERS: 'Manage Users',
  MANAGE_RECRUITMENT: 'Manage Recruitment',
  MANAGE_TIERS: 'Manage Tiers',
  VIEW_AUDIT_LOGS: 'View Audit Logs',
  MANAGE_SYSTEM: 'Manage Webhooks and Partners',
  MANAGE_CATALOG: 'Manage Catalog',
}

/** Nobody pays themselves, as a booster or as an advertiser: another admin does it. The owner can, who may be the only one. */
export const paysThemselves = (user: { id: string; is_owner?: boolean } | null, payee: string) => !!user && user.id === payee && !user.is_owner

/** What they read where the button would be. */
export const ANOTHER_ADMIN_PAYS = 'Another admin of the payments has to pay you'

/** For whoever cannot do something: who gives the permission, and where. */
export const whoGives = (permission: string) => (
  `The owner of the website can give you “${PERMISSIONS[permission]}” in Users.`
)
