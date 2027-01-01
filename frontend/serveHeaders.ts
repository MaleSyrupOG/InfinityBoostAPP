/** An address without its path. One that is only a path, as in the local demo, is the website itself, which the policy lets in already. */
export const origin = (url = '') => (/^(https?|wss?):\/\//.test(url) ? new URL(url).origin : '')

/** serve.json with the address of the API that this build calls. The pages let the browser talk to no other, so it cannot be one that is
 *  written there: each installation has its own. */
export const withTheApi = (text: string, env: Record<string, string | undefined>): string =>
  text.replace(/ __API__/g, () => ` ${origin(env.VITE_API_URL)}`.trimEnd()).replace(/ __LIVE__/g, () => ` ${origin(env.VITE_WS_URL)}`.trimEnd())
