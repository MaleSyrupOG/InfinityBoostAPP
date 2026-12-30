import { useState, Suspense } from 'react'
import { Outlet, Navigate } from 'react-router'
import { useAuth } from '../../context/AuthContext'
import { parseDiscordRoles } from '../../utils/discord'
import { SectionErrorBoundary } from '../ErrorBoundary'
import { hasRole } from '../../services/api/auth'
import { WebSocketProvider } from '../../context/WebSocketContext'
import AdvertiserSidebar from './AdvertiserSidebar'
import AdvertiserHeader from './AdvertiserHeader'
import AdvertiserStatsBar from './AdvertiserStatsBar'
import AdvertiserBreadcrumb from './AdvertiserBreadcrumb'
import AdvertiserPageSkeleton from './AdvertiserPageSkeleton'
import TierCard from './TierCard'

function AdvertiserLayout() {
  const { user, isLoading, isAuthenticated } = useAuth()
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false)
  const [mobileDrawerOpen, setMobileDrawerOpen] = useState(false)

  if (isLoading) {
    return null
  }

  if (!isAuthenticated) {
    return <Navigate to="/" replace />
  }

  const advertiserRoleId = import.meta.env.VITE_ADVERTISER_ROLE_ID
  const hasAdvertiserAccess = hasRole(user, 'advertiser') || hasRole(user, 'admin') ||
    (advertiserRoleId ? parseDiscordRoles(user?.discord_roles).includes(advertiserRoleId) : false)

  if (!hasAdvertiserAccess) {
    return <Navigate to="/" replace />
  }

  return (
    <WebSocketProvider>
    <div className="flex h-screen bg-wow-bg overflow-hidden">
      <AdvertiserSidebar
        collapsed={sidebarCollapsed}
        onToggleCollapse={() => setSidebarCollapsed((prev) => !prev)}
        mobileOpen={mobileDrawerOpen}
        onCloseMobile={() => setMobileDrawerOpen(false)}
      />

      <div className="flex-1 flex flex-col overflow-hidden">
        <AdvertiserHeader onOpenMobile={() => setMobileDrawerOpen(true)} />
        <AdvertiserStatsBar />
        <AdvertiserBreadcrumb />

        <main className="flex-1 overflow-y-auto p-6 space-y-6" data-lenis-prevent="true">
          <TierCard />
          <SectionErrorBoundary sectionName="Advertiser">
            <Suspense fallback={<AdvertiserPageSkeleton />}>
              <Outlet />
            </Suspense>
          </SectionErrorBoundary>
        </main>
      </div>
    </div>
    </WebSocketProvider>
  )
}

export default AdvertiserLayout
