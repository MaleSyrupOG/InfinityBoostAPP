import { useState, type ReactNode } from 'react'
import { useAuth } from '../context/AuthContext'
import { WORDS } from '../utils/applications'
import { loginAndGoTo } from '../utils/discordLogin'
import JoinDiscord from './JoinDiscord'

interface ServerFirstProps {
  /** `h2` in a part of a page that is for everybody. */
  title?: 'h1' | 'h2'
  /** Where they were, for who was not let in: they sign in again and go on there. Who is signed in is only asked about again. */
  back?: string
  /** What the server is for. */
  children?: ReactNode
}

/** For who is not in the Discord server: the way in and, once they have joined it, the way on. */
export default function ServerFirst({ title: Title = 'h1', back, children = 'It is where you get help with your orders, and only its members can order here.' }: ServerFirstProps) {
  const { isAsking, refreshUser } = useAuth()
  const [answer, setAnswer] = useState('')
  const askAgain = async () => {
    if (back) return loginAndGoTo(back)
    setAnswer(await refreshUser() ? WORDS.outside_still : "We couldn't load your account. Please try again.")
  }

  return (
    <>
      <Title className={`${Title === 'h1' ? 'text-3xl sm:text-4xl' : 'text-2xl'} font-bold text-balance`}>{WORDS.outside}</Title>
      <p className="mt-4 text-gray-400 text-balance">{children}</p>
      <div className={`mt-8 flex flex-wrap gap-3 ${Title === 'h1' ? 'justify-center' : ''}`}>
        <JoinDiscord isMain />
        <button type="button" className="btn-secondary" disabled={isAsking} onClick={() => void askAgain()}>{WORDS.outside_button}</button>
      </div>
      {answer && <p role="status" className="mt-4 text-sm text-yellow-400">{answer}</p>}
    </>
  )
}
