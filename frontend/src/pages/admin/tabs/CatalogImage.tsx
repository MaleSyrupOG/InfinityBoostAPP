import { useState, type ReactNode } from 'react'
import { ImagePlus, X } from 'lucide-react'
import { API_URL } from '../../../services/api'

const FOCUS = 'has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-wow-gold'
const ON_IT = 'w-9 h-9 max-md:w-11 max-md:h-11 flex items-center justify-center rounded-lg bg-black/70 text-white hover:bg-black cursor-pointer transition-colors'

/** The box of the browser for a file, out of sight and not hidden: the keyboard goes to it, and what is around it shows its focus. */
const FileInput = ({ disabled, onUpload }: { disabled: boolean; onUpload: (file: File) => void }) => (
  <input
    type="file" accept="image/*" className="sr-only" disabled={disabled}
    onChange={(event) => {
      const file = event.target.files?.[0]
      if (file) onUpload(file)
      event.target.value = ''  // the same file can be chosen again
    }}
  />
)

interface CatalogImageProps {
  /** What it is the image of. */
  name: string
  url: string | null
  isUploading: boolean
  onUpload: (file: File) => void
  /** It asks first. */
  onRemove: () => void
  /** In its form the buttons are under it, with their names. In a card they are on it. */
  isInForm?: boolean
}

/** The image of a game, a service or a bundle: to put it, to change it for another one and to take it off. */
export default function CatalogImage({ name, url, isUploading, onUpload, onRemove, isInForm = false }: CatalogImageProps) {
  const [broken, setBroken] = useState<string | null>(null)
  if (!url || url === broken) {
    return (
      <label className={`relative flex flex-col items-center justify-center gap-1 w-full h-32 rounded-lg border-2 border-dashed border-gray-600 bg-wow-card/30 text-gray-400 cursor-pointer hover:border-wow-gold transition-colors ${FOCUS}`}>
        <ImagePlus size={24} aria-hidden="true" />
        <span className="text-xs">{isUploading ? 'Uploading...' : 'Upload Image'}</span>
        {url && <span className="text-xs text-yellow-400">The old image is gone.</span>}
        <FileInput disabled={isUploading} onUpload={onUpload} />
      </label>
    )
  }
  const image = (
    <img src={url.startsWith('http') ? url : `${API_URL}${url}`} alt={name} onError={() => setBroken(url)} className="w-full h-32 object-cover rounded-lg" />
  )
  if (isInForm) {
    return (
      <div className="space-y-2">
        {image}
        <div className="flex gap-2">
          <label className={`relative btn-secondary text-sm flex-1 cursor-pointer ${FOCUS}`}>
            {isUploading ? 'Uploading...' : 'Replace Image'}
            <FileInput disabled={isUploading} onUpload={onUpload} />
          </label>
          <button type="button" onClick={onRemove} disabled={isUploading} className="btn-danger text-sm">Remove Image</button>
        </div>
      </div>
    )
  }
  return (
    <div className="relative">
      {image}
      {isUploading ? (
        <p role="status" className="absolute inset-0 flex items-center justify-center rounded-lg bg-black/70 text-sm text-white">Uploading...</p>
      ) : <div className="absolute top-2 right-2 flex gap-2">
        <label className={`relative ${ON_IT} ${FOCUS}`}>
          <ImagePlus size={16} aria-hidden="true" />
          <span className="sr-only">Replace the image of {name}</span>
          <FileInput disabled={isUploading} onUpload={onUpload} />
        </label>
        <button type="button" aria-label={`Remove the image of ${name}`} onClick={onRemove} className={ON_IT}><X size={16} /></button>
      </div>}
    </div>
  )
}

/** The image in a form. Without `children`, what it is of is not saved yet: there is nothing to put it on. */
export const ImageField = ({ children }: { children: ReactNode }) => (
  <div>
    <div className="text-sm font-medium mb-1">Image</div>
    {children ? (
      <>
        {children}
        <p className="text-xs text-gray-400 mt-1">JPEG, PNG, GIF or WebP, up to 5 MB.</p>
      </>
    ) : <p className="text-sm text-gray-400">You can add an image once it is saved.</p>}
  </div>
)
