import { useLayoutEffect, useRef, useState } from 'react'
import { Outlet, useLocation } from 'react-router'
import { ROUTES } from '../../constants/routes'
import PanelLayout from '../PanelLayout'
import { ToastProvider } from './shared/ToastProvider'
import AdminSidebar from './AdminSidebar'
import AdminBreadcrumb from './AdminBreadcrumb'
import AdminWalkthrough from './AdminWalkthrough'
import PageAccess from './PageAccess'
import PageSkeleton from './PageSkeleton'

/** Another page begins at its top, and not where the one of before was. It goes before the page, which can have its own place (useListPlace). */
function TopOfPage() {
  const { pathname } = useLocation()
  const here = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const main = here.current?.closest('main')
    if (main) main.scrollTop = 0
  }, [pathname])
  return <div ref={here} hidden />
}

export default function AdminLayout() {
  const [walkthroughTrigger, setWalkthroughTrigger] = useState(0)

  return (
    <ToastProvider>
      <PanelLayout
        home={ROUTES.admin}
        name="Admin"
        Menu={AdminSidebar}
        skeleton={<PageSkeleton />}
        bar={<><AdminBreadcrumb /><AdminWalkthrough triggerCount={walkthroughTrigger} /></>}
        before={<TopOfPage />}
        onStartGuide={() => setWalkthroughTrigger((n) => n + 1)}
      >
        <PageAccess><Outlet /></PageAccess>
      </PanelLayout>
    </ToastProvider>
  )
}
