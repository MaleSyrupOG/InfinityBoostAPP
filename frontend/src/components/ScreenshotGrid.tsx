import { useEffect, useState } from 'react'
import { useDeleteScreenshot } from '../hooks/useScreenshots'
import type { OrderScreenshot } from '../services/api'
import { formatLocalTime } from '../utils/orderTime'
import PrivateImage from './PrivateImage'

const nameOf = (screenshot: OrderScreenshot) => screenshot.caption || 'Progress screenshot'

interface ScreenshotGridProps {
  screenshots: OrderScreenshot[]
  renew: () => void
}

/** The pictures of an order. Each one opens in large, where whoever uploaded it, and the admins, can delete it. */
export default function ScreenshotGrid({ screenshots, renew }: ScreenshotGridProps) {
  const [openId, setOpenId] = useState<string | null>(null)
  const open = screenshots.find((screenshot) => screenshot.id === openId)

  return (
    <>
      <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-3">
        {screenshots.map((screenshot) => (
          <button
            key={screenshot.id}
            type="button"
            aria-label={`Open ${nameOf(screenshot)}`}
            onClick={() => setOpenId(screenshot.id)}
            className="relative group text-left"
          >
            <div className="aspect-video bg-gray-800 rounded-lg overflow-hidden">
              <PrivateImage
                link={screenshot.image_url}
                renew={renew}
                alt={nameOf(screenshot)}
                className="w-full h-full object-cover transition-transform group-hover:scale-105"
              />
            </div>
            {screenshot.caption && (
              <div className="absolute bottom-0 left-0 right-0 bg-gradient-to-t from-black/80 to-transparent p-2 rounded-b-lg">
                <p className="text-xs text-white truncate">{screenshot.caption}</p>
              </div>
            )}
          </button>
        ))}
      </div>
      {open && <LargeScreenshot key={open.id} screenshot={open} renew={renew} onClose={() => setOpenId(null)} />}
    </>
  )
}

function LargeScreenshot({ screenshot, renew, onClose }: {
  screenshot: OrderScreenshot
  renew: () => void
  onClose: () => void
}) {
  const [asked, setAsked] = useState(false)
  const deletion = useDeleteScreenshot()

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => { if (event.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  return (
    <div
      className="fixed inset-0 bg-black/90 z-50 flex items-center justify-center p-4"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-label={nameOf(screenshot)}
    >
      <div className="max-w-4xl w-full max-h-[90vh] flex flex-col" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between gap-4 mb-4">
          <div className="min-w-0">
            <div className="text-white font-medium break-words">{nameOf(screenshot)}</div>
            <div className="text-sm text-gray-400">
              By {screenshot.booster_name} • {formatLocalTime(screenshot.created_at)}
            </div>
          </div>
          <div className="flex items-center gap-2 flex-shrink-0">
            {screenshot.can_delete && (
              <button
                type="button"
                disabled={deletion.isPending}
                onClick={() => (asked ? deletion.mutate(screenshot) : setAsked(true))}
                className="text-sm text-red-400 hover:text-red-300 p-2 disabled:opacity-50"
              >
                {deletion.isPending ? 'Deleting...' : asked ? 'Delete it for everybody?' : 'Delete'}
              </button>
            )}
            <button
              type="button"
              aria-label="Close"
              onClick={onClose}
              className="text-white hover:text-wow-gold transition-colors p-2"
            >
              <svg className="w-6 h-6" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
              </svg>
            </button>
          </div>
        </div>
        <PrivateImage
          link={screenshot.image_url}
          renew={renew}
          alt={nameOf(screenshot)}
          className="max-h-[80vh] object-contain rounded-lg"
        />
      </div>
    </div>
  )
}
