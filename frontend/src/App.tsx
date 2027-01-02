import { Routes, Route, Navigate, useLocation, useParams } from 'react-router'
import { lazy, Suspense } from 'react'
import Layout from './components/Layout'
import InfinityLoader from './components/InfinityLoader'
import { PrivatePages } from './components/NoSession'
import { ROUTES } from './constants/routes'

// Lazy load pages for better initial load performance
const Home = lazy(() => import('./pages/Home'))
const Services = lazy(() => import('./pages/Services'))
const OrderLookup = lazy(() => import('./pages/OrderLookup'))
const Dashboard = lazy(() => import('./pages/Dashboard'))
const NotFound = lazy(() => import('./pages/NotFound'))
const JoinTeam = lazy(() => import('./pages/JoinTeam'))
const BundleDetail = lazy(() => import('./pages/BundleDetail'))
const ServiceDetail = lazy(() => import('./pages/ServiceDetail'))
const Raids = lazy(() => import('./pages/Raids'))
const RaidRunPage = lazy(() => import('./pages/RaidRunPage'))
const Affiliate = lazy(() => import('./pages/Affiliate'))
const DisputesPage = lazy(() => import('./pages/DisputesPage'))
const Settings = lazy(() => import('./pages/Settings'))
const AuthCallback = lazy(() => import('./pages/AuthCallback'))
const BoosterProfilePage = lazy(() => import('./pages/BoosterProfile'))
const TermsOfService = lazy(() => import('./pages/TermsOfService'))
const PrivacyPolicy = lazy(() => import('./pages/PrivacyPolicy'))
const LegalNotice = lazy(() => import('./pages/LegalNotice'))

// Advertiser layout and pages (lazy-loaded, code-split)
const AdvertiserLayout = lazy(() => import('./components/advertiser/AdvertiserLayout'))
const AdvertiserMyOrdersPage = lazy(() => import('./pages/advertiser/MyOrdersPage'))
const AdvertiserCreateOrderPage = lazy(() => import('./pages/advertiser/CreateOrderPage'))
const AdvertiserPaymentsPage = lazy(() => import('./pages/advertiser/PaymentsPage'))
const TierHistoryPage = lazy(() => import('./pages/advertiser/TierHistoryPage'))

// Booster layout and pages (lazy-loaded, code-split)
const BoosterLayout = lazy(() => import('./components/booster/BoosterLayout'))
const QueuePage = lazy(() => import('./pages/booster/QueuePage'))
const MyOrdersPage = lazy(() => import('./pages/booster/MyOrdersPage'))
const EarningsPage = lazy(() => import('./pages/booster/EarningsPage'))
const PerformancePage = lazy(() => import('./pages/booster/PerformancePage'))
const BoosterRaidsPage = lazy(() => import('./pages/booster/RaidsPage'))
const BoosterRunPage = lazy(() => import('./pages/booster/RunPage'))

// Admin layout and pages (lazy-loaded, code-split)
const AdminLayout = lazy(() => import('./components/admin/AdminLayout'))
const CommandCenter = lazy(() => import('./pages/admin/CommandCenter'))
const OrdersTab = lazy(() => import('./pages/admin/tabs/OrdersTab'))
const DisputesTab = lazy(() => import('./pages/admin/tabs/DisputesTab'))
const RaidsTab = lazy(() => import('./pages/admin/tabs/RaidsTab'))
const AdminRunPage = lazy(() => import('./pages/admin/RunPage'))
const BulkImportTab = lazy(() => import('./pages/admin/tabs/BulkImportTab'))
const BoosterPaysTab = lazy(() => import('./pages/admin/tabs/BoosterPaysTab'))
const AdvertiserPaysTab = lazy(() => import('./pages/admin/tabs/AdvertiserPaysTab'))
const TransactionsTab = lazy(() => import('./pages/admin/tabs/TransactionsTab'))
const RatesTab = lazy(() => import('./pages/admin/tabs/RatesTab'))
const ReceiversTab = lazy(() => import('./pages/admin/tabs/ReceiversTab'))
const UsersTab = lazy(() => import('./pages/admin/tabs/UsersTab'))
const ApplicationsTab = lazy(() => import('./pages/admin/tabs/ApplicationsTab'))
const ReviewsTab = lazy(() => import('./pages/admin/tabs/ReviewsTab'))
const AnalyticsTab = lazy(() => import('./pages/admin/tabs/AnalyticsTab'))
const OperationsTab = lazy(() => import('./pages/admin/tabs/OperationsTab'))
const GamesTab = lazy(() => import('./pages/admin/tabs/GamesTab'))
const ServicesTab = lazy(() => import('./pages/admin/tabs/ServicesTab'))
const BundlesTab = lazy(() => import('./pages/admin/tabs/BundlesTab'))
const PartnersTab = lazy(() => import('./pages/admin/tabs/PartnersTab'))
const AuditLogTab = lazy(() => import('./pages/admin/tabs/AuditLogTab'))
const OrderDetail = lazy(() => import('./pages/admin/OrderDetail'))

function PageLoader() {
  return (
    <div className="min-h-[50vh] flex flex-col items-center justify-center gap-4">
      <InfinityLoader size="lg" color="gold" />
      <span className="text-midnight-silver/60 text-sm">Loading...</span>
    </div>
  )
}

/** The bundles are a tab of Services. The page of one of them has another address, and somebody can ask for it by this one. */
function ToBundles() {
  const { id } = useParams<{ id: string }>()
  const params = new URLSearchParams(useLocation().search)
  if (id) return <Navigate to={{ pathname: ROUTES.bundleDetail(id), search: params.toString() }} replace />
  params.set('category', 'bundles')
  return <Navigate to={{ pathname: ROUTES.services, search: params.toString() }} replace />
}

/** To be an advertiser is a choice of Join Team. Old messages still have this address. */
function ToJoinAsAdvertiser() {
  const params = new URLSearchParams(useLocation().search)
  params.set('as', 'advertiser')
  return <Navigate to={{ pathname: ROUTES.joinTeam, search: params.toString() }} replace />
}

function App() {
  // Don't block render while checking auth - let the page load immediately
  return (
    <Suspense fallback={<PageLoader />}>
      <Routes>
        {/* Public site with header/footer */}
        <Route path="/" element={<Layout />}>
          <Route index element={<Home />} />
          <Route path="services" element={<Services />} />
          <Route path="join-team" element={<JoinTeam />} />
          <Route path="become-advertiser" element={<ToJoinAsAdvertiser />} />
          <Route path="bundles/:id?" element={<ToBundles />} />
          <Route path="bundle/:id" element={<BundleDetail />} />
          <Route path="service/:id" element={<ServiceDetail />} />
          <Route path="raids" element={<Raids />} />
          <Route path="raids/:number" element={<RaidRunPage />} />
          <Route path="boosters/:id" element={<BoosterProfilePage />} />
          <Route path="affiliate" element={<Affiliate />} />
          <Route element={<PrivatePages />}>
            <Route path="lookup" element={<OrderLookup />} />
            <Route path="disputes" element={<DisputesPage />} />
            <Route path="settings" element={<Settings />} />
            <Route path="dashboard" element={<Dashboard />} />
            {/* It opens in the card of the rewards */}
            <Route path="dashboard/tier/history" element={<Navigate to="/dashboard?section=tier-history" replace />} />
          </Route>
          <Route path="auth/callback" element={<AuthCallback />} />
          <Route path="terms" element={<TermsOfService />} />
          <Route path="privacy" element={<PrivacyPolicy />} />
          <Route path="legal" element={<LegalNotice />} />
          <Route path="*" element={<NotFound />} />
        </Route>

        {/* Booster dashboard with sidebar layout (separate from public layout) */}
        <Route path="/booster" element={<BoosterLayout />}>
          <Route index element={<Navigate to="/booster/queue" replace />} />
          <Route path="queue" element={<QueuePage />} />
          <Route path="orders" element={<MyOrdersPage />} />
          {/* The messages that Discord has already still go there */}
          <Route path="rolling" element={<Navigate to="/booster/queue" replace />} />
          <Route path="assigned" element={<Navigate to="/booster/orders" replace />} />
          <Route path="raids" element={<BoosterRaidsPage />} />
          <Route path="raids/:number" element={<BoosterRunPage />} />
          <Route path="earnings" element={<EarningsPage />} />
          <Route path="performance" element={<PerformancePage />} />
        </Route>

        {/* Advertiser dashboard with sidebar layout (separate from public layout) */}
        <Route path="/advertiser" element={<AdvertiserLayout />}>
          <Route index element={<Navigate to="/advertiser/orders" replace />} />
          <Route path="orders" element={<AdvertiserMyOrdersPage />} />
          {/* Each order says its own */}
          <Route path="commissions" element={<Navigate to="/advertiser/orders?commission=waiting" replace />} />
          <Route path="create" element={<AdvertiserCreateOrderPage />} />
          <Route path="earnings" element={<AdvertiserPaymentsPage />} />
          <Route path="tier/history" element={<TierHistoryPage />} />
        </Route>

        {/* Admin dashboard with sidebar layout (separate from public layout) */}
        <Route path="/admin" element={<AdminLayout />}>
          <Route index element={<CommandCenter />} />
          <Route path="orders" element={<OrdersTab />} />
          <Route path="orders/:id" element={<OrderDetail />} />
          <Route path="orders/import" element={<BulkImportTab />} />
          <Route path="orders/disputes" element={<DisputesTab />} />
          <Route path="raids" element={<RaidsTab />} />
          <Route path="raids/:number" element={<AdminRunPage />} />
          <Route path="payments/booster" element={<BoosterPaysTab />} />
          <Route path="payments/advertiser" element={<AdvertiserPaysTab />} />
          <Route path="payments/transactions" element={<TransactionsTab />} />
          <Route path="payments/receivers" element={<ReceiversTab />} />
          <Route path="payments/rates" element={<RatesTab />} />
          <Route path="people/users" element={<UsersTab />} />
          <Route path="people/applications" element={<ApplicationsTab />} />
          <Route path="people/reviews" element={<ReviewsTab />} />
          <Route path="analytics/revenue" element={<AnalyticsTab />} />
          <Route path="analytics/operations" element={<OperationsTab />} />
          <Route path="catalog/games" element={<GamesTab />} />
          <Route path="catalog/services" element={<ServicesTab />} />
          <Route path="catalog/bundles" element={<BundlesTab />} />
          {/* Redirect old system/services path */}
          <Route path="system/services" element={<Navigate to="/admin/catalog/services" replace />} />
          <Route path="system/partners" element={<PartnersTab />} />
          <Route path="system/audit" element={<AuditLogTab />} />
          {/* Its numbers are in Command Center */}
          <Route path="stats" element={<Navigate to="/admin" replace />} />
        </Route>
      </Routes>
    </Suspense>
  )
}

export default App
