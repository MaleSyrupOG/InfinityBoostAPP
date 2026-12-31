import { Navigate, Outlet } from 'react-router'
import { useAuth } from '../context/AuthContext'
import SignInFirst from './SignInFirst'
import QueryError from './ui/QueryError'

/** The API could not say who is signed in. They are not out: it is asked again when it said, or when they want. */
export function SessionUnread() {
  const { asksAgain, isAsking, refreshUser } = useAuth()
  return (
    <div className="container mx-auto max-w-xl p-4">
      <QueryError error={null} onRetry={refreshUser} what="your account" retrying={isAsking}>
        {asksAgain && <p className="text-sm text-gray-400 mb-2">This page tries again by itself in a moment.</p>}
      </QueryError>
    </div>
  )
}

/** What a panel is for who cannot open it: who has another role goes home, and nobody goes out while it is not known who they are. */
export default function NoSession() {
  const { isUnread, isAuthenticated } = useAuth()
  if (isAuthenticated) return <Navigate to="/" replace />
  return <main>{isUnread ? <SessionUnread /> : <SignInFirst />}</main>
}

/** The private pages of the website. It says over them that it is not known who they are (Layout.tsx). */
export function PrivatePages() {
  const { isAuthenticated, isLoading, isUnread } = useAuth()
  if (isAuthenticated) return <Outlet />
  return isLoading || isUnread ? null : <SignInFirst />
}
