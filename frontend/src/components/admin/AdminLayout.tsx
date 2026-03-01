import { useState, Suspense } from 'react'
import { Outlet, Navigate } from 'react-router'
import { useAuth } from '../../context/AuthContext'
import { WebSocketProvider } from '../../context/WebSocketContext'
import { ToastProvider } from './shared/ToastProvider'
import AdminSidebar from './AdminSidebar'
import AdminHeader from './AdminHeader'
import AdminStatsBar from './AdminStatsBar'
import AdminBreadcrumb from './AdminBreadcrumb'
import PageSkeleton from './PageSkeleton'

function AdminLayout() {
  const { user, isLoading, isAuthenticated } = useAuth()
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false)
  const [mobileDrawerOpen, setMobileDrawerOpen] = useState(false)

  if (isLoading) {
    return null
  }

  if (!isAuthenticated || user?.role !== 'admin') {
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
        />

        <div className="flex-1 flex flex-col overflow-hidden">
          <AdminHeader onOpenMobile={() => setMobileDrawerOpen(true)} />
          <AdminStatsBar />
          <AdminBreadcrumb />

          <main className="flex-1 overflow-y-auto p-6" data-lenis-prevent="true">
            <Suspense fallback={<PageSkeleton />}>
              <Outlet />
            </Suspense>
          </main>
        </div>
      </div>
    </ToastProvider>
    </WebSocketProvider>
  )
}

export default AdminLayout
