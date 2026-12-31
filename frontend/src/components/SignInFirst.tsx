import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { ROUTES } from '../constants/routes'
import LoginButton from './LoginButton'
import { SEO } from './SEO'

interface SignInProps {
  /** `h2` in a part of a page that is for everybody. */
  title?: 'h1' | 'h2'
  /** What it is for. */
  children: ReactNode
  /** What else can be done. */
  others?: ReactNode
}

/** What is only for whoever has an account, for who is not signed in. They come back to where they press the button. */
export function SignIn({ title: Title = 'h1', children, others }: SignInProps) {
  return (
    <>
      <Title className={`${Title === 'h1' ? 'text-3xl' : 'text-2xl'} font-bold`}>Sign in first</Title>
      <p className="mt-4 text-gray-400">{children}</p>
      <div className="mt-8 flex flex-wrap justify-center gap-3">
        <LoginButton />
        {others}
      </div>
    </>
  )
}

/** What every private page is for who is not signed in. */
export default function SignInFirst() {
  return (
    <div className="mx-auto max-w-xl px-4 py-24 text-center">
      <SEO title="Sign in first" description="This page is for whoever has an account." keywords="sign in" noIndex />
      <SignIn others={<Link to={ROUTES.home} className="btn-secondary">Back to home</Link>}>
        This page is for whoever has an account, and you come back to it.
      </SignIn>
    </div>
  )
}
