import { useState } from 'react'

interface AvatarProps {
  src: string | null | undefined
  /** Whose it is. The page says it next to the picture, so a screen reader does not say it twice. */
  name: string | null | undefined
  /** Its size, and the size of the letter. */
  className?: string
}

/** The picture of somebody, or the first letter of their name when there is none or it does not load. */
export default function Avatar({ src, name, className = 'w-8 h-8 text-sm' }: AvatarProps) {
  // Which one did not load, and not that one did not: another picture is worth another try
  const [failed, setFailed] = useState<string | null>(null)
  const shape = `${className} rounded-full shrink-0`

  if (src && src !== failed) return <img src={src} alt="" data-avatar="" className={`${shape} object-cover`} onError={() => setFailed(src)} />
  return (
    // Painted and not written: it is not a part of the name for who copies it, looks for it or hears it
    <span
      aria-hidden="true"
      data-avatar=""
      data-letter={[...(name ?? '').trim()][0]?.toUpperCase() ?? '?'}
      className={`${shape} inline-flex items-center justify-center bg-gray-700 font-medium leading-none text-gray-300 before:content-[attr(data-letter)]`}
    />
  )
}
