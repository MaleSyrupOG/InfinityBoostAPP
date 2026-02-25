import { useState, Suspense } from 'react'
import { Outlet, Navigate } from 'react-router'
import { useAuth } from '../../context/AuthContext'
import { useOrderWebSocket } from '../../hooks/useWebSocket'
import BoosterSidebar from './BoosterSidebar'
import BoosterHeader from './BoosterHeader'
import BoosterStatsBar from './BoosterStatsBar'
import BoosterBreadcrumb from './BoosterBreadcrumb'
import BoosterPageSkeleton from './BoosterPageSkeleton'

function BoosterLayout() {
  const { user, isLoading, isAuthenticated } = useAuth()
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false)
  const [mobileDrawerOpen, setMobileDrawerOpen] = useState(false)
  useOrderWebSocket()

  if (isLoading) {
    return null
  }

  if (!isAuthenticated || (user?.role !== 'booster' && user?.role !== 'admin')) {
    return <Navigate to="/" replace />
  }

  return (
    <div className="flex h-screen bg-wow-bg overflow-hidden">
      <BoosterSidebar
        collapsed={sidebarCollapsed}
        onToggleCollapse={() => setSidebarCollapsed((prev) => !prev)}
        mobileOpen={mobileDrawerOpen}
        onCloseMobile={() => setMobileDrawerOpen(false)}
      />

      <div className="flex-1 flex flex-col overflow-hidden">
        <BoosterHeader onOpenMobile={() => setMobileDrawerOpen(true)} />
        <BoosterStatsBar />
        <BoosterBreadcrumb />

        <main className="flex-1 overflow-y-auto p-6" data-lenis-prevent="true">
          <Suspense fallback={<BoosterPageSkeleton />}>
            <Outlet />
          </Suspense>
        </main>
      </div>
    </div>
  )
}

export default BoosterLayout
