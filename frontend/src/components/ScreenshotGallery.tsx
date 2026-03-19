import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { customerExperienceApi, OrderScreenshot } from '../services/api'
import { resolveUploadUrl } from '../services/api/client'

interface ScreenshotGalleryProps {
  orderId: string
  orderStatus: string
}

export default function ScreenshotGallery({ orderId, orderStatus }: ScreenshotGalleryProps) {
  const [selectedImage, setSelectedImage] = useState<OrderScreenshot | null>(null)

  const { data, isLoading } = useQuery({
    queryKey: ['screenshots', orderId],
    queryFn: () => customerExperienceApi.getScreenshots(orderId),
    enabled: orderStatus === 'in_progress' || orderStatus === 'completed',
    refetchInterval: 60000,
  })

  const screenshots: OrderScreenshot[] = data?.data || []

  if (orderStatus !== 'in_progress' && orderStatus !== 'completed') return null
  if (isLoading) {
    return (
      <div className="card p-6 animate-pulse">
        <div className="h-6 bg-gray-700 rounded w-1/3 mb-4"></div>
        <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
          <div className="aspect-video bg-gray-700 rounded"></div>
          <div className="aspect-video bg-gray-700 rounded"></div>
          <div className="aspect-video bg-gray-700 rounded"></div>
        </div>
      </div>
    )
  }

  if (screenshots.length === 0) return null

  const formatTime = (dateString: string) => {
    return new Date(dateString).toLocaleString('en-US', {
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    })
  }

  return (
    <>
      <div className="card p-6">
        <h3 className="text-lg font-bold mb-4 flex items-center gap-2">
          <span className="text-xl">📸</span>
          Progress Screenshots ({screenshots.length})
        </h3>

        <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-3">
          {screenshots.map((screenshot) => (
            <div
              key={screenshot.id}
              className="relative group cursor-pointer"
              onClick={() => setSelectedImage(screenshot)}
            >
              <div className="aspect-video bg-gray-800 rounded-lg overflow-hidden">
                <img
                  src={resolveUploadUrl(screenshot.image_url)}
                  alt={screenshot.caption || 'Progress screenshot'}
                  className="w-full h-full object-cover transition-transform group-hover:scale-105"
                />
              </div>
              <div className="absolute inset-0 bg-black/0 group-hover:bg-black/40 transition-colors rounded-lg flex items-center justify-center">
                <span className="opacity-0 group-hover:opacity-100 transition-opacity text-white text-2xl">
                  🔍
                </span>
              </div>
              {screenshot.caption && (
                <div className="absolute bottom-0 left-0 right-0 bg-gradient-to-t from-black/80 to-transparent p-2 rounded-b-lg">
                  <p className="text-xs text-white truncate">{screenshot.caption}</p>
                </div>
              )}
            </div>
          ))}
        </div>

        <div className="text-xs text-gray-500 mt-4">
          Screenshots uploaded by your booster showing progress
        </div>
      </div>

      {/* Lightbox Modal */}
      {selectedImage && (
        <div
          className="fixed inset-0 bg-black/90 z-50 flex items-center justify-center p-4"
          onClick={() => setSelectedImage(null)}
        >
          <div className="max-w-4xl w-full max-h-[90vh] flex flex-col" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between mb-4">
              <div>
                <div className="text-white font-medium">{selectedImage.caption || 'Progress Screenshot'}</div>
                <div className="text-sm text-gray-400">
                  By {selectedImage.booster_name} • {formatTime(selectedImage.created_at)}
                </div>
              </div>
              <button
                onClick={() => setSelectedImage(null)}
                className="text-white hover:text-wow-gold transition-colors p-2"
              >
                <svg className="w-6 h-6" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
                </svg>
              </button>
            </div>
            <img
              src={resolveUploadUrl(selectedImage.image_url)}
              alt={selectedImage.caption || 'Progress screenshot'}
              className="max-h-[80vh] object-contain rounded-lg"
            />
          </div>
        </div>
      )}
    </>
  )
}
