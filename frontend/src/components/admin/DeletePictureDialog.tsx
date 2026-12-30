import { ConfirmAction } from './shared'

/** The picture of a game, a service or a bundle, and what deletes it. */
export interface PictureToDelete {
  of: string
  onDelete: () => void
}

/** The file is deleted, and the form does not wait for its button to do it. `picture`: null while it is closed. */
export default function DeletePictureDialog({ picture, onClose }: { picture: PictureToDelete | null; onClose: () => void }) {
  return (
    <ConfirmAction
      isOpen={picture !== null}
      onConfirm={() => {
        picture?.onDelete()
        onClose()
      }}
      onCancel={onClose}
      title="Delete Picture"
      message={`The picture of ${picture?.of} is deleted at once, and the website shows ${picture?.of} without a picture until you upload another one.`}
      confirmLabel="Delete"
    />
  )
}
