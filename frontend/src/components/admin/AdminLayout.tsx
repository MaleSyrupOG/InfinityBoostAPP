import { useState } from 'react'
import { Outlet } from 'react-router'
import { ROUTES } from '../../constants/routes'
import PanelLayout from '../PanelLayout'
import AdminSidebar from './AdminSidebar'
import AdminBreadcrumb from './AdminBreadcrumb'
import AdminWalkthrough from './AdminWalkthrough'
import PageAccess from './PageAccess'
import PageSkeleton from './PageSkeleton'

export default function AdminLayout() {
  const [walkthroughTrigger, setWalkthroughTrigger] = useState(0)

  return (
    <PanelLayout
      home={ROUTES.admin}
      name="Admin"
      Menu={AdminSidebar}
      skeleton={<PageSkeleton />}
      bar={<><AdminBreadcrumb /><AdminWalkthrough triggerCount={walkthroughTrigger} /></>}
      onStartGuide={() => setWalkthroughTrigger((n) => n + 1)}
    >
      <PageAccess><Outlet /></PageAccess>
    </PanelLayout>
  )
}
