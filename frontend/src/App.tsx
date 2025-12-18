import { Routes, Route } from 'react-router-dom'
import Layout from './components/Layout'
import Home from './pages/Home'
import Services from './pages/Services'
import OrderLookup from './pages/OrderLookup'
import Dashboard from './pages/Dashboard'
import AdminDashboard from './pages/AdminDashboard'
import BoosterDashboard from './pages/BoosterDashboard'
import JoinTeam from './pages/JoinTeam'
import Rewards from './pages/Rewards'
import Bundles from './pages/Bundles'
import Affiliate from './pages/Affiliate'
import GiftCards from './pages/GiftCards'
import DisputesPage from './pages/DisputesPage'
import AuthCallback from './pages/AuthCallback'
import { useAuth } from './context/AuthContext'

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
    <Routes>
      <Route path="/" element={<Layout />}>
        <Route index element={<Home />} />
        <Route path="services" element={<Services />} />
        <Route path="lookup" element={<OrderLookup />} />
        <Route path="join-team" element={<JoinTeam />} />
        <Route path="rewards" element={<Rewards />} />
        <Route path="bundles" element={<Bundles />} />
        <Route path="affiliate" element={<Affiliate />} />
        <Route path="gift-cards" element={<GiftCards />} />
        <Route path="disputes" element={<DisputesPage />} />
        <Route path="dashboard" element={<Dashboard />} />
        <Route path="booster" element={<BoosterDashboard />} />
        <Route path="admin" element={<AdminDashboard />} />
        <Route path="auth/callback" element={<AuthCallback />} />
      </Route>
    </Routes>
  )
}

export default App
