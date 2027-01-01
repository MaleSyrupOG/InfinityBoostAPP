/** What the owner can let an admin do, with the name that the panel shows and the API says (backend/app/permissions.py). */
export const PERMISSIONS: Record<string, string> = {
  MANAGE_ORDERS: 'Manage Orders',
  MANAGE_PAYMENTS: 'Manage Payments',
  MANAGE_USERS: 'Manage Users',
  MANAGE_RECRUITMENT: 'Manage Recruitment',
  MANAGE_TIERS: 'Manage Tiers',
  VIEW_AUDIT_LOGS: 'View Audit Logs',
  MANAGE_SYSTEM: 'Manage Partners',
  MANAGE_CATALOG: 'Manage Catalog',
}

/** What the owner reads under one that does not open all of its page (who_changes_the_rates in backend/app/permissions.py). */
export const PERMISSION_NOTES: Record<string, string> = {
  MANAGE_TIERS: 'They read Rates & Rewards, and give a tier to somebody else. Only you change what is in it.',
}

/** What the key of a partner can do, with the names of the API. */
export const PARTNER_PERMISSIONS: Record<string, string> = {
  'catalog:read': 'Read the catalog',
  'orders:create': 'Create orders',
  'orders:read': 'Read orders',
}

/** Nobody pays themselves, as a booster or as an advertiser: another admin does it. The owner can, who may be the only one. */
export const paysThemselves = (user: { id: string; is_owner?: boolean } | null, payee: string) => !!user && user.id === payee && !user.is_owner

/** What they read where the button would be. */
export const ANOTHER_ADMIN_PAYS = 'Another admin with Manage Payments has to pay you'

/** Is it their own order, as its customer or its advertiser? Then another admin cancels it once it has begun. The owner can. Who writes down its
 *  gold, and why, is said by the API (another_writes): it is not whoever does the order either. */
export const isTheirOwn = (
  user: { id: string; is_owner?: boolean } | null, order: { customer_id: string | null; advertiser_id: string | null },
) => !!user && !user.is_owner && [order.customer_id, order.advertiser_id].includes(user.id)

/** Nobody writes down the gold of their own order, gives it back or changes its price. What they read where the buttons would be, in the words of
 *  the API (GOLD_OF_YOUR_OWN). */
export const ANOTHER_ADMIN_WRITES = 'It is your own order: another admin, or the owner, writes down its gold and its price.'

/** And once their order has begun, or the limit of their seat has passed, another admin cancels it too. */
export const ANOTHER_ADMIN_CANCELS = 'It is your own order: another admin, or the owner, cancels it now.'

/** Once it is being done, there is no gold to write down in an order, nor a price to change. */
export const hasGoldToWrite = (order: { status: string }) => !['in_progress', 'completed'].includes(order.status)

/** For whoever cannot do something: who gives the permission, and where. */
export const whoGives = (permission: string) => (
  `The owner of the website can give you “${PERMISSIONS[permission]}” in Users.`
)
