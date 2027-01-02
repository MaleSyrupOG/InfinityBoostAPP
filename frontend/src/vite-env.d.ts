/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_URL: string
  readonly VITE_DISCORD_CLIENT_ID: string
  readonly VITE_DISCORD_REDIRECT_URI: string
  /** vite.config.ts has the one that is used without it. */
  readonly VITE_DISCORD_INVITE_URL: string
  /** The address of this website. vite.config.ts takes it from the settings of the build (site.ts). */
  readonly SITE_URL: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
