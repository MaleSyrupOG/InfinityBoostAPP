import { useState, Suspense } from 'react'
import { Outlet, Navigate } from 'react-router'
import { Menu } from 'lucide-react'
import { useAuth } from '../../context/AuthContext'
import { ToastProvider } from './shared/ToastProvider'
import AdminSidebar from './AdminSidebar'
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
    <ToastProvider>
      <div className="flex h-screen bg-wow-bg overflow-hidden">
        <AdminSidebar
          collapsed={sidebarCollapsed}
          onToggleCollapse={() => setSidebarCollapsed((prev) => !prev)}
          mobileOpen={mobileDrawerOpen}
          onCloseMobile={() => setMobileDrawerOpen(false)}
        />

        <div className="flex-1 flex flex-col overflow-hidden">
          {/* Mobile top bar */}
          <div className="md:hidden flex items-center gap-3 px-4 py-3 border-b border-wow-accent/30 bg-wow-card">
            <button
              type="button"
              onClick={() => setMobileDrawerOpen(true)}
              className="p-1.5 rounded-lg text-gray-400 hover:text-white hover:bg-wow-accent/50 transition-colors"
              aria-label="Open navigation"
            >
              <Menu size={22} />
            </button>
            <span className="text-wow-gold font-bold text-lg tracking-tight">
              Infinity Boost
            </span>
          </div>

          <AdminStatsBar />
          <AdminBreadcrumb />

          <main className="flex-1 overflow-y-auto p-6">
            <Suspense fallback={<PageSkeleton />}>
              <Outlet />
            </Suspense>
          </main>
        </div>
      </div>
    </ToastProvider>
  )
}

export default AdminLayout
