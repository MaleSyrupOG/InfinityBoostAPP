import { useActionableCounts } from '../../hooks/useActionableCounts'
import { useAuth } from '../../context/AuthContext'
import { ROUTES } from '../../constants/routes'
import { hasPermission } from '../../services/api/auth'
import { ADMIN_PAGES } from '../../utils/panels'
import PanelSidebar, { type PanelMenuProps } from '../PanelSidebar'
import { pageNeeds } from './PageAccess'

export default function AdminSidebar(props: PanelMenuProps) {
  const counts = useActionableCounts()
  const { user } = useAuth()

  const pages = ADMIN_PAGES
    .map((section) => ({
      ...section,
      items: section.items.filter((item) => {
        const needs = pageNeeds(item.to)
        return !needs || hasPermission(user, needs.permission)
      }),
    }))
    .filter((section) => section.items.length > 0)

  return (
    <PanelSidebar
      {...props}
      pages={pages}
      badges={{
        [ROUTES.adminOrders]: counts.pendingOrders,
        [ROUTES.adminDisputes]: counts.openDisputes,
        [ROUTES.adminPeopleApplications]: counts.openApplications,
        [ROUTES.adminPaymentsBooster]: counts.unpaidBoosters,
        [ROUTES.adminPaymentsAdvertiser]: counts.unpaidAdvertisers,
        [ROUTES.adminPaymentsReceivers]: counts.ordersWithoutReceiver,
      }}
    />
  )
}
