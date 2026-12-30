import { useState, Suspense } from 'react'
import { Outlet, Navigate } from 'react-router'
import { useAuth } from '../../context/AuthContext'
import { SectionErrorBoundary } from '../ErrorBoundary'
import { hasPermission, hasRole } from '../../services/api/auth'
import { WebSocketProvider } from '../../context/WebSocketContext'
import { ToastProvider } from './shared/ToastProvider'
import AdminSidebar from './AdminSidebar'
import AdminHeader from './AdminHeader'
import AdminStatsBar from './AdminStatsBar'
import AdminBreadcrumb from './AdminBreadcrumb'
import AdminWalkthrough from './AdminWalkthrough'
import PageAccess from './PageAccess'
import PageSkeleton from './PageSkeleton'

function AdminLayout() {
  const { user, isLoading, isAuthenticated } = useAuth()
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false)
  const [mobileDrawerOpen, setMobileDrawerOpen] = useState(false)
  const [walkthroughTrigger, setWalkthroughTrigger] = useState(0)
  const startWalkthrough = () => setWalkthroughTrigger((n) => n + 1)

  if (isLoading) {
    return null
  }

  if (!isAuthenticated || !hasRole(user, 'admin')) {
    return <Navigate to="/" replace />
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
          <AdminHeader
            onOpenMobile={() => setMobileDrawerOpen(true)}
            onStartWalkthrough={startWalkthrough}
          />
          {hasPermission(user, 'MANAGE_ORDERS') && <AdminStatsBar />}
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
