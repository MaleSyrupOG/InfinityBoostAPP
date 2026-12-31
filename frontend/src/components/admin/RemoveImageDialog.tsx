import { ConfirmAction } from './shared'

/** The image of a game, a service or a bundle, and what takes it off. */
export interface ImageToRemove {
  of: string
  onRemove: () => void
}

/** The file is deleted, and the form does not wait for its button to do it. `image`: null while it is closed. */
export default function RemoveImageDialog({ image, onClose }: { image: ImageToRemove | null; onClose: () => void }) {
  return (
    <ConfirmAction
      isOpen={image !== null}
      onConfirm={() => {
        image?.onRemove()
        onClose()
      }}
      onCancel={onClose}
      title="Remove Image"
      message={`The image of ${image?.of} is deleted at once, and the website shows ${image?.of} without an image until you upload another one.`}
      confirmLabel="Remove Image"
    />
  )
}
