import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { DISCORD_INVITE_URL, ROUTES } from '../constants'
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
      <Title className={`${Title === 'h1' ? 'text-3xl sm:text-4xl' : 'text-2xl'} font-bold`}>Sign In First</Title>
      <p className="mt-4 text-gray-400 text-balance">{children}</p>
      <p className="mt-2 text-gray-400 text-balance">
        You have to be in our Discord server:{' '}
        <a href={DISCORD_INVITE_URL} target="_blank" rel="noopener noreferrer" className="text-wow-gold hover:underline">join it</a> before you sign in.
      </p>
      <div className="mt-8 flex flex-col-reverse sm:flex-row sm:justify-center gap-3">
        {others}
        <LoginButton />
      </div>
    </>
  )
}

/** What every private page is for who is not signed in. */
export default function SignInFirst() {
  return (
    <div className="mx-auto max-w-xl px-4 py-24 text-center">
      <SEO title="Sign In First" description="You need an account to see this page." keywords="sign in" noIndex />
      <SignIn others={<Link to={ROUTES.home} className="btn-secondary">Back to Home</Link>}>
        You need an account to see this page. We bring you back here after you sign in.
      </SignIn>
    </div>
  )
}
