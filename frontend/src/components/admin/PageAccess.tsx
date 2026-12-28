import type { ReactNode } from 'react'
import { useLocation } from 'react-router'
import { useAuth } from '../../context/AuthContext'
import { hasPermission } from '../../services/api/auth'

/** The permission that the API asks for in each page of the panel, and what the page is for. The start of the panel is for every
 *  admin: it shows what each account can do. */
const PAGES: Record<string, { permission: string; does: string }> = {
  '/admin/stats': { permission: 'MANAGE_ORDERS', does: 'view the statistics' },
  '/admin/orders': { permission: 'MANAGE_ORDERS', does: 'manage the orders' },
  '/admin/payments/booster': { permission: 'MANAGE_PAYMENTS', does: 'manage the payouts' },
  '/admin/payments/advertiser': { permission: 'MANAGE_PAYMENTS', does: 'manage the payouts' },
  '/admin/payments/transactions': { permission: 'MANAGE_PAYMENTS', does: 'view the transactions' },
  '/admin/payments/receivers': { permission: 'MANAGE_PAYMENTS', does: 'manage the gold receivers' },
  '/admin/payments/rates': { permission: 'MANAGE_TIERS', does: 'manage rates and rewards' },
  '/admin/people/users': { permission: 'MANAGE_USERS', does: 'manage the users' },
  '/admin/people/applications': { permission: 'MANAGE_RECRUITMENT', does: 'manage the applications' },
  '/admin/people/reviews': { permission: 'MANAGE_ORDERS', does: 'view the reviews' },
  '/admin/analytics': { permission: 'MANAGE_ORDERS', does: 'view the analytics' },
  '/admin/catalog': { permission: 'MANAGE_CATALOG', does: 'manage the catalog' },
  '/admin/system/webhooks': { permission: 'VIEW_AUDIT_LOGS', does: 'manage the webhooks' },
  '/admin/system/audit': { permission: 'VIEW_AUDIT_LOGS', does: 'view the audit log' },
  '/admin/system/partners': { permission: 'MANAGE_ORDERS', does: 'manage the partners' },
}

/** What a page of the panel asks for: also the ones under it, like the page of one order. */
export function pageNeeds(path: string) {
  return Object.entries(PAGES).find(([page]) => path === page || path.startsWith(`${page}/`))?.[1]
}

export const permissionName = (permission: string) => (
  permission.split('_').map((word) => word[0] + word.slice(1).toLowerCase()).join(' ')
)

/** A page of the panel, or why the account cannot use it. The API refuses it too. */
export default function PageAccess({ children }: { children: ReactNode }) {
  const { user } = useAuth()
  const needs = pageNeeds(useLocation().pathname)
  if (!needs || hasPermission(user, needs.permission)) return children
  return (
    <div role="alert" className="rounded-xl border border-red-500/30 bg-red-500/5 p-6 text-center">
      <p className="text-red-400 mb-2">You don't have permission to {needs.does}.</p>
      <p className="text-sm text-gray-400">A superadmin can give you “{permissionName(needs.permission)}” in Users.</p>
    </div>
  )
}
