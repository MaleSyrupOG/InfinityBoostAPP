/** The address of this website and of its API, for what the search engines and a link that is shared read. The build has both: the one where
 *  they come back from Discord (VITE_DISCORD_REDIRECT_URI), and the one that the pages call (VITE_API_URL). */
import { origin } from './serveHeaders'

type Env = Record<string, string | undefined>

/** The website of today, for a build that does not say another. It is written nowhere else, but for the files of public/, which the build changes. */
export const DOMAIN = 'infinityboost.me'
const SITE = `https://${DOMAIN}`, API = `https://api.${DOMAIN}`

export const siteOf = (env: Env): string => origin(env.VITE_DISCORD_REDIRECT_URI) || SITE

/** A file of public/ that says where the website is, with the address of this build. The API can be a path of the website, and it is /api if the
 *  build says only where the website is. robots.txt closes /api to most of the search engines, so there they read the sitemap.xml of the website. */
export const withItsAddress = (text: string, env: Env): string => {
  const isPath = env.VITE_API_URL || origin(env.VITE_DISCORD_REDIRECT_URI)
  return text.split(API).join(origin(env.VITE_API_URL) || (isPath ? SITE : API)).split(SITE).join(siteOf(env))
}
