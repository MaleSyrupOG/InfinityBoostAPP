import { toast } from 'sonner'

/** Copies this and says what the browser answered. Whether it did, for the button that shows it too. */
export async function copy(what: 'Link' | 'Code' | 'Key', text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text) // there is no clipboard at all without https
    toast.success(`${what} copied`)
    return true
  } catch {
    toast.error('Your browser does not let the page copy it')
    return false
  }
}
