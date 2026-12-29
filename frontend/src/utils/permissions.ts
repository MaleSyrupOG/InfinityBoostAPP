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

/** For whoever cannot do something: who gives the permission, and where. */
export const whoGives = (permission: string) => (
  `The owner of the website can give you “${PERMISSIONS[permission]}” in Users.`
)
