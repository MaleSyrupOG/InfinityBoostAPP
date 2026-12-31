import { Link } from 'react-router'
import { ROUTES } from '../constants/routes'
import LoginButton from './LoginButton'
import { SEO } from './SEO'

/** What every private page is for who is not signed in. */
export default function SignInFirst() {
  return (
    <div className="mx-auto max-w-xl px-4 py-24 text-center">
      <SEO title="Sign in first" description="This page is for whoever has an account." keywords="sign in" noIndex />
      <h1 className="text-3xl font-bold">Sign in first</h1>
      <p className="mt-4 text-gray-400">This page is for whoever has an account, and you come back to it.</p>
      <div className="mt-8 flex flex-wrap justify-center gap-3">
        <LoginButton />
        <Link to={ROUTES.home} className="btn-secondary">Back to home</Link>
      </div>
    </div>
  )
}
