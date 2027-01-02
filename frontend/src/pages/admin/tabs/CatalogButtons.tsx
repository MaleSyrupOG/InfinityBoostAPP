interface CatalogButtonsProps {
  isOn: boolean
  onEdit: () => void
  onTurn: (on: boolean) => void
  onDelete: () => void
}

/** What can be done with something of the catalogue, at the end of its card. */
export default function CatalogButtons({ isOn, onEdit, onTurn, onDelete }: CatalogButtonsProps) {
  return (
    <div className="flex gap-2 mt-auto pt-3">
      <button type="button" onClick={onEdit} className="btn-secondary text-sm flex-1 px-3 py-1.5">Edit</button>
      <button type="button" onClick={() => onTurn(!isOn)} className="btn-secondary text-sm flex-1 px-2 py-1.5 whitespace-nowrap">{isOn ? 'Turn Off' : 'Turn On'}</button>
      <button type="button" onClick={onDelete} className="btn-danger text-sm px-3 py-1">Delete</button>
    </div>
  )
}

/** The notice after a change: from its card something is only turned on or off, and its form saves everything. */
export function whatWasDone(what: string, changes: { is_active?: boolean }): string {
  if (Object.keys(changes).length > 1 || changes.is_active === undefined) return `${what} updated`
  return `${what} turned ${changes.is_active ? 'on' : 'off'}`
}

/** Whether something is sold, in its form. */
export const ON_OR_OFF = [['true', 'On'], ['false', 'Off']] as const
