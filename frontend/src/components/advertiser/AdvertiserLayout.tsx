import { useState, Suspense } from 'react'
import { Outlet } from 'react-router'
import { useAuth } from '../../context/AuthContext'
import { SectionErrorBoundary } from '../ErrorBoundary'
import { canOpenPanel } from '../../utils/panels'
import { ROUTES } from '../../constants/routes'
import { WebSocketProvider } from '../../context/WebSocketContext'
import AdvertiserSidebar from './AdvertiserSidebar'
import PanelHeader from '../PanelHeader'
import NoSession from '../NoSession'
import AdvertiserStatsBar from './AdvertiserStatsBar'
import AdvertiserPageSkeleton from './AdvertiserPageSkeleton'

function AdvertiserLayout() {
  const { user, isLoading } = useAuth()
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false)
  const [mobileDrawerOpen, setMobileDrawerOpen] = useState(false)

  if (isLoading) {
    return null
  }

  if (!canOpenPanel(user, ROUTES.advertiser)) {
    return <NoSession />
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
        <PanelHeader home={ROUTES.advertiser} onOpenMobile={() => setMobileDrawerOpen(true)} />
        <AdvertiserStatsBar />

        <main className="flex-1 overflow-y-auto p-6" data-lenis-prevent="true">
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
