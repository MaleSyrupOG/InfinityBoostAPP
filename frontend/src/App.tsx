import { Routes, Route } from 'react-router-dom'
import { lazy, Suspense } from 'react'
import Layout from './components/Layout'
import { useAuth } from './context/AuthContext'

// Lazy load pages for better initial load performance
const Home = lazy(() => import('./pages/Home'))
const Services = lazy(() => import('./pages/Services'))
const OrderLookup = lazy(() => import('./pages/OrderLookup'))
const Dashboard = lazy(() => import('./pages/Dashboard'))
const AdminDashboard = lazy(() => import('./pages/AdminDashboard'))
const BoosterDashboard = lazy(() => import('./pages/BoosterDashboard'))
const AdvertiserDashboard = lazy(() => import('./pages/AdvertiserDashboard'))
const JoinTeam = lazy(() => import('./pages/JoinTeam'))
const Rewards = lazy(() => import('./pages/Rewards'))
const Bundles = lazy(() => import('./pages/Bundles'))
const BundleDetail = lazy(() => import('./pages/BundleDetail'))
const Affiliate = lazy(() => import('./pages/Affiliate'))
const GiftCards = lazy(() => import('./pages/GiftCards'))
const DisputesPage = lazy(() => import('./pages/DisputesPage'))
const Settings = lazy(() => import('./pages/Settings'))
const AuthCallback = lazy(() => import('./pages/AuthCallback'))
const TermsOfService = lazy(() => import('./pages/TermsOfService'))
const PrivacyPolicy = lazy(() => import('./pages/PrivacyPolicy'))
const LegalNotice = lazy(() => import('./pages/LegalNotice'))

// Loading spinner for lazy-loaded components
function PageLoader() {
  return (
    <div className="min-h-[50vh] flex items-center justify-center">
      <div className="text-wow-gold text-xl animate-pulse">Loading...</div>
    </div>
  )
}

function App() {
  const { isLoading } = useAuth()

  if (isLoading) {
    return (
      <div className="min-h-screen flex items-center justify-center">
        <div className="text-wow-gold text-xl">Loading...</div>
      </div>
    )
  }

  return (
    <Suspense fallback={<PageLoader />}>
      <Routes>
        <Route path="/" element={<Layout />}>
          <Route index element={<Home />} />
          <Route path="services" element={<Services />} />
          <Route path="lookup" element={<OrderLookup />} />
          <Route path="join-team" element={<JoinTeam />} />
          <Route path="rewards" element={<Rewards />} />
          <Route path="bundles" element={<Bundles />} />
          <Route path="bundle/:id" element={<BundleDetail />} />
          <Route path="affiliate" element={<Affiliate />} />
          <Route path="gift-cards" element={<GiftCards />} />
          <Route path="disputes" element={<DisputesPage />} />
          <Route path="settings" element={<Settings />} />
          <Route path="dashboard" element={<Dashboard />} />
          <Route path="booster" element={<BoosterDashboard />} />
          <Route path="advertiser" element={<AdvertiserDashboard />} />
          <Route path="admin" element={<AdminDashboard />} />
          <Route path="auth/callback" element={<AuthCallback />} />
          <Route path="terms" element={<TermsOfService />} />
          <Route path="privacy" element={<PrivacyPolicy />} />
          <Route path="legal" element={<LegalNotice />} />
        </Route>
      </Routes>
    </Suspense>
  )
}

export default App
