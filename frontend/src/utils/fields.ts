/** What is wrong with a name that the API wants with 2 to 50 letters: the one of a character, or its realm. */
export function nameProblem(what: string, value: string): string | undefined {
  const { length } = value.trim()
  if (!length) return `${what} is required`
  if (length < 2) return `${what} must be at least 2 characters`
  return length > 50 ? `${what} must be 50 characters or less` : undefined
}

/** The keyboard goes to the first thing of a form that is wrong. It has to be drawn as wrong already. */
export const goToFirstWrong = (form: HTMLElement | null) => form?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus()
