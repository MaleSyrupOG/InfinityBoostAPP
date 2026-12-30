/** The file of a page did not download, as each browser says it: Chrome, Firefox and Safari, and Vite for its styles. */
export const didNotDownload = (error: Error | null) =>
  /dynamically imported module|importing a module script failed|not a valid javascript mime type|unable to preload css/i.test(error?.message ?? '')
