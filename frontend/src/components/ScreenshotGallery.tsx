import { useScreenshots } from '../hooks/useScreenshots'
import ScreenshotGrid from './ScreenshotGrid'

/** The pictures of an order for whoever follows it. Nothing if there are none. */
export default function ScreenshotGallery({ orderId }: { orderId: string }) {
  const { screenshots, renew } = useScreenshots(orderId)

  if (screenshots.length === 0) return null
  return (
    <div className="card p-6">
      <h3 className="text-lg font-bold mb-4 flex items-center gap-2">
        <span className="text-xl">📸</span>
        Progress Screenshots ({screenshots.length})
      </h3>
      <ScreenshotGrid screenshots={screenshots} renew={renew} />
      <div className="text-xs text-gray-500 mt-4">Pictures of the progress, from the boosters of this order</div>
    </div>
  )
}
