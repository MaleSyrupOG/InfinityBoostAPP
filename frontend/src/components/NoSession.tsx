import { Navigate } from 'react-router'
import { useAuth } from '../context/AuthContext'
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

/** What a private page is for who has no account in it: they go home, and nobody goes out while it is not known who they are. */
export default function NoSession() {
  const { isUnread } = useAuth()
  return isUnread ? <SessionUnread /> : <Navigate to="/" replace />
}
