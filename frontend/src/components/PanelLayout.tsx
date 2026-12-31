import { useState, Suspense, type ComponentType, type ReactNode } from 'react'
import { Outlet } from 'react-router'
import { useAuth } from '../context/AuthContext'
import { WebSocketProvider } from '../context/WebSocketContext'
import { canOpenPanel } from '../utils/panels'
import { SectionErrorBoundary } from './ErrorBoundary'
import NoSession from './NoSession'
import PanelHeader from './PanelHeader'
import type { PanelMenuProps } from './PanelSidebar'

interface PanelLayoutProps {
  /** The first page of the panel. */
  home: string
  /** How the message calls it if it breaks. */
  name: string
  Menu: ComponentType<PanelMenuProps>
  /** What there is while a page comes. */
  skeleton: ReactNode
  /** Between the header and the page. */
  bar?: ReactNode
  /** Before each page, and never hidden while one comes. */
  before?: ReactNode
  onStartGuide?: () => void
  children?: ReactNode
}

/** The base of the three panels: who can open it, its header, its menu and its page. */
export default function PanelLayout({ home, name, Menu, skeleton, bar, before, onStartGuide, children = <Outlet /> }: PanelLayoutProps) {
  const { user, isLoading } = useAuth()
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false)
  const [mobileDrawerOpen, setMobileDrawerOpen] = useState(false)

  if (isLoading) {
    return null
  }

  if (!canOpenPanel(user, home)) {
    return <NoSession />
  }

  return (
    <WebSocketProvider>
      <div className="flex h-screen bg-wow-bg overflow-hidden">
        <Menu
          collapsed={sidebarCollapsed}
          onToggleCollapse={() => setSidebarCollapsed((prev) => !prev)}
          mobileOpen={mobileDrawerOpen}
          onCloseMobile={() => setMobileDrawerOpen(false)}
          onStartGuide={onStartGuide}
        />

        <div className="flex-1 flex flex-col overflow-hidden">
          <PanelHeader home={home} onOpenMobile={() => setMobileDrawerOpen(true)} onStartGuide={onStartGuide} />
          {bar}

          <main className="flex-1 overflow-y-auto p-6" data-lenis-prevent="true">
            <SectionErrorBoundary sectionName={name}>
              {before}
              <Suspense fallback={skeleton}>{children}</Suspense>
            </SectionErrorBoundary>
          </main>
        </div>
      </div>
    </WebSocketProvider>
  )
}
