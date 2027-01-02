import { useState, type ReactNode } from 'react'
import { resolveUploadUrl } from '../services/api/client'

interface PrivateImageProps {
  /** The link that the API signed for this file. It ends some minutes after it was read. */
  link: string
  /** Reads again what brought the link. */
  renew: () => unknown
  alt: string
  className?: string
  /** What to show if it cannot be read, where the sentence does not fit. */
  fallback?: ReactNode
}

/** A picture that only opens with a link of the API. Once it is painted it stays, also when its link ends or changes.
 *  If it cannot be read, the page asks for a new link and tries that one. */
export default function PrivateImage({ link, renew, alt, className = '', fallback }: PrivateImageProps) {
  const [tried, setTried] = useState(link)
  const [failed, setFailed] = useState(false)

  // Only another link is worth another try: a file that is lost would be asked for without end.
  if (failed && link !== tried) {
    setTried(link)
    setFailed(false)
  }

  if (failed) {
    return fallback ?? (
      <div className={`${className} flex items-center justify-center p-2 text-center text-xs text-gray-400`}>
        This picture cannot be shown
      </div>
    )
  }
  return (
    <img
      src={resolveUploadUrl(tried)}
      alt={alt}
      className={className}
      onError={() => {
        setFailed(true)
        if (link === tried) renew()
      }}
    />
  )
}
