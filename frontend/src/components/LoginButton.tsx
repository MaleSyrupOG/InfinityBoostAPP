import { useLocation } from 'react-router'
import { ROUTES } from '../constants/routes'
import { loginAndGoTo } from '../utils/discordLogin'
import { DiscordIcon } from './JoinDiscord'

/** From these there is nothing to come back to. */
const NOWHERE: string[] = [ROUTES.home, ROUTES.authCallback]

/** The button of Discord. It comes back to `back` or, without it, to the page where it is pressed, with all of its address. */
export default function LoginButton({ className = '', back, onPress }: { className?: string; back?: string; onPress?: () => void }) {
  const { pathname, search, hash } = useLocation()
  return (
    <button
      type="button"
      className={`btn-primary inline-flex items-center justify-center gap-2 ${className}`}
      onClick={() => {
        void loginAndGoTo(back ?? (NOWHERE.includes(pathname) ? undefined : pathname + search + hash))
        onPress?.()
      }}
    >
      <DiscordIcon /> Sign in with Discord
    </button>
  )
}
