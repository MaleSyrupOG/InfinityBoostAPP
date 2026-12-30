import { useState, Suspense } from 'react'
import { Outlet } from 'react-router'
import { useAuth } from '../../context/AuthContext'
import { SectionErrorBoundary } from '../ErrorBoundary'
import { canOpenPanel } from '../../utils/panels'
import { ROUTES } from '../../constants/routes'
import { WebSocketProvider } from '../../context/WebSocketContext'
import { ToastProvider } from './shared/ToastProvider'
import AdminSidebar from './AdminSidebar'
import PanelHeader from '../PanelHeader'
import NoSession from '../NoSession'
import AdminBreadcrumb from './AdminBreadcrumb'
import AdminWalkthrough from './AdminWalkthrough'
import PageAccess from './PageAccess'
import PageSkeleton from './PageSkeleton'

function AdminLayout() {
  const { user, isLoading } = useAuth()
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false)
  const [mobileDrawerOpen, setMobileDrawerOpen] = useState(false)
  const [walkthroughTrigger, setWalkthroughTrigger] = useState(0)
  const startWalkthrough = () => setWalkthroughTrigger((n) => n + 1)

  if (isLoading) {
    return null
  }

  if (!canOpenPanel(user, ROUTES.admin)) {
    return <NoSession />
  }

  return (
    <WebSocketProvider>
    <ToastProvider>
      <div className="flex h-screen bg-wow-bg overflow-hidden">
        <AdminSidebar
          collapsed={sidebarCollapsed}
          onToggleCollapse={() => setSidebarCollapsed((prev) => !prev)}
          mobileOpen={mobileDrawerOpen}
          onCloseMobile={() => setMobileDrawerOpen(false)}
          onStartWalkthrough={startWalkthrough}
        />

        <div className="flex-1 flex flex-col overflow-hidden">
          <PanelHeader home={ROUTES.admin} onOpenMobile={() => setMobileDrawerOpen(true)} onStartGuide={startWalkthrough} />
          <AdminBreadcrumb />

          <main className="flex-1 overflow-y-auto p-6" data-lenis-prevent="true">
            <SectionErrorBoundary sectionName="Admin">
              <Suspense fallback={<PageSkeleton />}>
                <PageAccess><Outlet /></PageAccess>
              </Suspense>
            </SectionErrorBoundary>
          </main>
        </div>
      </div>
      <AdminWalkthrough triggerCount={walkthroughTrigger} />
    </ToastProvider>
    </WebSocketProvider>
  )
}

export default AdminLayout
