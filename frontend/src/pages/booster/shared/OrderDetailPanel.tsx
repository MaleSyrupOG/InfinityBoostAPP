import { useRef } from 'react'
import { UseMutationResult } from '@tanstack/react-query'
import { Order, OrderBooster, LiveTracking } from '../../../services/api'
import GroupComposition from '../../../components/GroupComposition'
import { BOOST_STEPS, formatGold, formatDate, getStatusColor } from './boosterHelpers'
import RollCountdown from './RollCountdown'

interface OrderDetailPanelProps {
  selectedOrder: Order
  userId: string
  tracking: LiveTracking | undefined
  screenshots: any[]
  updateTrackingMutation: UseMutationResult<any, any, { orderId: string; step: string }>
  uploadScreenshotMutation: UseMutationResult<any, any, { orderId: string; file: File; caption?: string }>
}

export default function OrderDetailPanel({
  selectedOrder,
  userId,
  tracking,
  screenshots,
  updateTrackingMutation,
  uploadScreenshotMutation,
}: OrderDetailPanelProps) {
  const fileInputRef = useRef<HTMLInputElement>(null)

  const handleFileUpload = async (orderId: string, file: File) => {
    const caption = prompt('Add a caption (optional):')
    uploadScreenshotMutation.mutate({ orderId, file, caption: caption || undefined })
  }

  return (
    <div className="space-y-6">
      {/* Order Info Card */}
      <div className="card p-6">
        <div className="flex items-start justify-between gap-4 mb-4">
          <div>
            <h2 className="text-xl font-bold text-wow-gold">{selectedOrder.order_number}</h2>
            <p className="text-gray-400">{selectedOrder.service_name || '[Custom Order]'}</p>
          </div>
          <span className={`px-3 py-1 rounded ${getStatusColor(selectedOrder.status)}`}>
            {selectedOrder.status === 'rolling' ? '\uD83C\uDFB2 ROLLING' : selectedOrder.status.replace('_', ' ')}
          </span>
        </div>

        <div className="grid grid-cols-2 gap-4 text-sm">
          <div>
            <span className="text-gray-500">Character:</span>
            <div className="font-medium">{selectedOrder.character_name}</div>
          </div>
          <div>
            <span className="text-gray-500">Realm:</span>
            <div className="font-medium">{selectedOrder.character_realm}</div>
          </div>
          <div>
            <span className="text-gray-500">Region:</span>
            <div className="font-medium">{selectedOrder.region.toUpperCase()}</div>
          </div>
          <div>
            <span className="text-gray-500">Faction:</span>
            <div className="font-medium capitalize">{selectedOrder.faction}</div>
          </div>
          <div>
            <span className="text-gray-500">Total Gold:</span>
            <div className="font-medium text-wow-gold">{formatGold(selectedOrder.total_gold)}</div>
          </div>
          <div>
            <span className="text-gray-500">Your Cut (65%):</span>
            <div className="font-medium text-green-400">
              {(() => {
                const myBoosterRecord = selectedOrder.order_boosters?.find(
                  (ob: OrderBooster) => ob.booster_id === userId
                )
                if (myBoosterRecord?.payout_amount != null) {
                  return formatGold(myBoosterRecord.payout_amount)
                }
                return selectedOrder.total_gold > 0
                  ? formatGold(Math.floor(selectedOrder.total_gold * 0.65))
                  : 'TBD'
              })()}
            </div>
          </div>
          {selectedOrder.roll_ends_at && selectedOrder.status === 'rolling' && (
            <div className="col-span-2">
              <span className="text-gray-500">Roll Ends In:</span>
              <div className="font-medium text-2xl">
                <RollCountdown endTime={selectedOrder.roll_ends_at} />
              </div>
            </div>
          )}
          <div className="col-span-2">
            <span className="text-gray-500">Created:</span>
            <div className="font-medium">{formatDate(selectedOrder.created_at)}</div>
          </div>
          {selectedOrder.notes && (
            <div className="col-span-2">
              <span className="text-gray-500">Notes:</span>
              <div className="mt-1 p-3 bg-midnight-void/50 rounded text-gray-300">
                {selectedOrder.notes}
              </div>
            </div>
          )}
        </div>

        {/* Group Composition */}
        <div className="mt-6 pt-4 border-t border-gray-700">
          <GroupComposition
            orderBoosters={selectedOrder.order_boosters || []}
            requiredBoosters={selectedOrder.required_boosters || 1}
            assemblyStatus={selectedOrder.assembly_status}
            fallbackBoosterName={selectedOrder.booster_id ? 'You' : null}
            showPayouts={false}
          />
        </div>

        {/* Roll Info for Rolling Orders */}
        {selectedOrder.status === 'rolling' && (
          <div className="mt-6 p-4 bg-purple-500/10 border border-purple-500/30 rounded-lg">
            <h3 className="text-lg font-bold text-purple-400 mb-4 flex items-center gap-2">
              <span>{'\uD83C\uDFB2'}</span> Order Open for Roll
            </h3>
            <div className="text-center">
              <p className="text-gray-300 mb-2">
                This order is currently open for rolling.
              </p>
              <p className="text-sm text-gray-400">
                Head to Discord to roll for this order!
              </p>
            </div>
          </div>
        )}
      </div>

      {/* Tracking Update Section - Only for assigned orders */}
      {selectedOrder.status === 'in_progress' && selectedOrder.booster_id === userId && (
        <div className="card p-6">
          <h3 className="text-lg font-bold mb-4 flex items-center gap-2">
            <span>{'\uD83D\uDCCD'}</span> Update Progress
          </h3>

          <div className="space-y-3">
            {BOOST_STEPS.slice(0, -1).map((step, index) => {
              const currentStepIndex = BOOST_STEPS.findIndex(
                (s) => s.value === (tracking?.current_step || 'waiting')
              )
              const isActive = index <= currentStepIndex
              const isCurrent = step.value === (tracking?.current_step || 'waiting')

              return (
                <button
                  key={step.value}
                  onClick={() =>
                    updateTrackingMutation.mutate({
                      orderId: selectedOrder.id,
                      step: step.value,
                    })
                  }
                  disabled={updateTrackingMutation.isPending}
                  className={`w-full p-4 rounded-lg text-left transition-all flex items-center gap-4 ${
                    isCurrent
                      ? 'bg-wow-gold/20 border-2 border-wow-gold'
                      : isActive
                      ? 'bg-green-500/10 border border-green-500/30'
                      : 'bg-midnight-void/50 border border-gray-700 hover:border-gray-600'
                  }`}
                >
                  <span className="text-2xl">{step.icon}</span>
                  <div className="flex-1">
                    <div className={`font-medium ${isCurrent ? 'text-wow-gold' : ''}`}>
                      {step.label}
                    </div>
                    <div className="text-sm text-gray-500">{step.description}</div>
                  </div>
                  {isCurrent && (
                    <span className="text-xs bg-wow-gold text-black px-2 py-1 rounded">
                      CURRENT
                    </span>
                  )}
                </button>
              )
            })}
          </div>

          {tracking?.step_updated_at && (
            <div className="text-xs text-gray-500 mt-4 text-center">
              Last updated: {formatDate(tracking.step_updated_at)}
            </div>
          )}
        </div>
      )}

      {/* Screenshot Upload Section */}
      {selectedOrder.status === 'in_progress' && selectedOrder.booster_id === userId && (
        <div className="card p-6">
          <h3 className="text-lg font-bold mb-4 flex items-center gap-2">
            <span>{'\uD83D\uDCF8'}</span> Screenshots ({screenshots.length}/20)
          </h3>

          {/* Upload Button */}
          <div className="mb-4">
            <input
              ref={fileInputRef}
              type="file"
              accept="image/*"
              onChange={(e) => {
                const file = e.target.files?.[0]
                if (file) {
                  handleFileUpload(selectedOrder.id, file)
                }
              }}
              className="hidden"
              id="screenshot-upload"
            />
            <label
              htmlFor="screenshot-upload"
              className="btn-secondary w-full flex items-center justify-center gap-2 cursor-pointer"
            >
              {uploadScreenshotMutation.isPending ? (
                'Uploading...'
              ) : (
                <>
                  <span>{'\uD83D\uDCE4'}</span> Upload Screenshot
                </>
              )}
            </label>
            <p className="text-xs text-gray-500 mt-2 text-center">
              Max 5MB per image. Customer will be notified.
            </p>
          </div>

          {/* Screenshots Grid */}
          {screenshots.length > 0 && (
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
              {screenshots.map((ss: any) => (
                <div key={ss.id} className="relative group">
                  <img
                    src={ss.image_url}
                    alt={ss.caption || 'Screenshot'}
                    className="w-full h-24 object-cover rounded-lg"
                  />
                  {ss.caption && (
                    <div className="absolute bottom-0 left-0 right-0 bg-black/70 text-xs p-1 rounded-b-lg truncate">
                      {ss.caption}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}

          {screenshots.length === 0 && (
            <div className="text-center py-4 text-gray-500 text-sm">
              No screenshots uploaded yet
            </div>
          )}
        </div>
      )}
    </div>
  )
}
