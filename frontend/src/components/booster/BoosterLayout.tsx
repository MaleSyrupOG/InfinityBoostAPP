import { useState, Suspense } from 'react'
import { Outlet } from 'react-router'
import { useAuth } from '../../context/AuthContext'
import { SectionErrorBoundary } from '../ErrorBoundary'
import { canOpenPanel } from '../../utils/panels'
import { ROUTES } from '../../constants/routes'
import { WebSocketProvider } from '../../context/WebSocketContext'
import BoosterSidebar from './BoosterSidebar'
import PanelHeader from '../PanelHeader'
import NoSession from '../NoSession'
import BoosterPageSkeleton from './BoosterPageSkeleton'

function BoosterLayout() {
  const { user, isLoading } = useAuth()
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false)
  const [mobileDrawerOpen, setMobileDrawerOpen] = useState(false)

  if (isLoading) {
    return null
  }

  if (!canOpenPanel(user, ROUTES.booster)) {
    return <NoSession />
  }

  return (
    <WebSocketProvider>
    <div className="flex h-screen bg-wow-bg overflow-hidden">
      <BoosterSidebar
        collapsed={sidebarCollapsed}
        onToggleCollapse={() => setSidebarCollapsed((prev) => !prev)}
        mobileOpen={mobileDrawerOpen}
        onCloseMobile={() => setMobileDrawerOpen(false)}
      />

      <div className="flex-1 flex flex-col overflow-hidden">
        <PanelHeader home={ROUTES.booster} onOpenMobile={() => setMobileDrawerOpen(true)} />

        <main className="flex-1 overflow-y-auto p-6" data-lenis-prevent="true">
          <SectionErrorBoundary sectionName="Booster">
            <Suspense fallback={<BoosterPageSkeleton />}>
              <Outlet />
            </Suspense>
          </SectionErrorBoundary>
        </main>
      </div>
    </div>
    </WebSocketProvider>
  )
}

export default BoosterLayout
