import { useState, type ReactNode } from 'react'
import { API_URL } from '../services/api'
import { categoryIcon } from '../utils/categories'

/** Where the picture of something that is sold is. */
export const pictureUrl = (url: string): string => (url.startsWith('http') ? url : `${API_URL}${url}`)

interface CatalogPictureProps {
  src: string | null
  alt: string
  /** Of the service, or `bundles`. */
  category: string
  /** Its size and its corners. */
  className: string
  /** What is written over it. */
  children?: ReactNode
}

/** The picture of a service or of a bundle, in the list and on its page. Without one, or if it does not load, there is the icon of what it is. */
export default function CatalogPicture({ src, alt, category, className, children }: CatalogPictureProps) {
  const [failed, setFailed] = useState<string>()
  const Icon = categoryIcon(category)
  return (
    <div className={`relative overflow-hidden ${className}`}>
      {src && src !== failed ? (
        <img
          src={pictureUrl(src)} alt={alt} className="w-full h-full object-cover group-hover:scale-105 transition-transform" loading="lazy"
          onError={() => setFailed(src)}
        />
      ) : (
        <div className="w-full h-full flex items-center justify-center bg-gradient-to-br from-wow-accent to-wow-card">
          <Icon className="w-1/4 h-1/3 text-wow-gold/70" strokeWidth={1.25} aria-hidden="true" />
        </div>
      )}
      {children}
    </div>
  )
}
