import type { ReactNode } from 'react'

interface TabsProps<Id extends string> {
  /** What they choose between, for who does not see them. */
  label: string
  tabs: readonly { id: Id; name: string; more?: ReactNode }[]
  open: Id
  onOpen: (id: Id) => void
  /** The id of what they open (tabPanel). */
  panel: string
}

/** The tabs of a page. Which one is open is in the address (useAsked). */
export function Tabs<Id extends string>({ label, tabs, open, onOpen, panel }: TabsProps<Id>) {
  return (
    <div role="tablist" aria-label={label} className="flex w-full sm:w-auto shrink-0 bg-gray-800 rounded-lg overflow-hidden">
      {tabs.map(({ id, name, more }) => (
        <button
          key={id}
          id={`tab-${id}`}
          type="button"
          role="tab"
          aria-selected={open === id}
          aria-controls={panel}
          onClick={() => onOpen(id)}
          className={`flex flex-1 flex-col sm:flex-row items-center justify-center gap-x-2 gap-y-1 max-md:min-h-[44px] px-4 py-2 text-sm font-medium whitespace-nowrap transition-colors ${
            open === id ? 'bg-wow-gold text-black' : 'text-gray-400 hover:text-gray-200'
          }`}
        >
          {name}
          {more && <span className={`text-xs px-1.5 py-0.5 rounded-full ${open === id ? 'bg-black/20' : 'bg-wow-accent text-gray-300'}`}>{more}</span>}
        </button>
      ))}
    </div>
  )
}

/** For what is under them. */
export const tabPanel = (panel: string, open: string) => ({ role: 'tabpanel', id: panel, 'aria-labelledby': `tab-${open}` })
