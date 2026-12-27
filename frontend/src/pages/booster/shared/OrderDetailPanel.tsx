import StatusBadge from '../../../components/ui/StatusBadge'
import { formatQuotedGold, orderPrice } from '../../../utils/format'
import { useRef, useState } from 'react'
import { UseMutationResult } from '@tanstack/react-query'
import TeamPanel from './TeamPanel'
import { Order, OrderBooster, OrderRoll, LiveTracking } from '../../../services/api'
import GroupComposition from '../../../components/GroupComposition'
import { BOOST_STEPS } from './boosterHelpers'
import { formatUtcTime } from '../../../utils/orderTime'
import RollCountdown, { deadline } from './RollCountdown'
import { resolveUploadUrl } from '../../../services/api/client'
import { GAME_ROLES, GAME_ROLE_LABELS, GameRole } from '../../../utils/wow-constants'

interface OrderDetailPanelProps {
  selectedOrder: Order
  userId: string
  tracking: LiveTracking | undefined
  trackingLoading: boolean
  screenshots: any[]
  updateTrackingMutation: UseMutationResult<any, any, { orderId: string; step: string }>
  uploadScreenshotMutation: UseMutationResult<any, any, { orderId: string; file: File; caption?: string }>
  onRoll?: (orderId: string, role: GameRole) => void
  isRolling?: boolean
  myRoll?: OrderRoll | null
  allRolls?: OrderRoll[]
  rollsLoading?: boolean
  onComplete?: (orderId: string) => void
  completePending?: boolean
}

export default function OrderDetailPanel({
  selectedOrder,
  userId,
  tracking,
  trackingLoading,
  screenshots,
  updateTrackingMutation,
  uploadScreenshotMutation,
  onRoll,
  isRolling,
  myRoll,
  allRolls,
  rollsLoading,
  onComplete,
  completePending,
}: OrderDetailPanelProps) {
  const fileInputRef = useRef<HTMLInputElement>(null)
  const completeButtonRef = useRef<HTMLButtonElement>(null)
  const [showStepConfirm, setShowStepConfirm] = useState(false)
  const [showCompleteConfirm, setShowCompleteConfirm] = useState(false)
  const [pendingUpload, setPendingUpload] = useState<{ orderId: string; file: File } | null>(null)
  const [captionInput, setCaptionInput] = useState('')
  // The rest of the team reads the stages and adds screenshots.
  const movesStages = selectedOrder.booster_id === userId

  const handleFileUpload = async (orderId: string, file: File) => {
    setPendingUpload({ orderId, file })
    setCaptionInput('')
  }

  const submitUpload = () => {
    if (!pendingUpload) return
    uploadScreenshotMutation.mutate({
      orderId: pendingUpload.orderId,
      file: pendingUpload.file,
      caption: captionInput.trim() || undefined,
    })
    setPendingUpload(null)
    setCaptionInput('')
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
          <StatusBadge status={selectedOrder.status} size="md" />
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
            <div className="font-medium text-wow-gold">{orderPrice(selectedOrder)}</div>
          </div>
          <div>
            <span className="text-gray-500">Your Cut:</span>
            <div className="font-medium text-green-400">
              {(() => {
                const myBoosterRecord = selectedOrder.order_boosters?.find(
                  (ob: OrderBooster) => ob.booster_id === userId
                )
                if (myBoosterRecord?.payout_amount != null) {
                  return formatQuotedGold(myBoosterRecord.payout_amount)
                }
                return formatQuotedGold(selectedOrder.my_payout ?? 0)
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
            <div className="font-medium">{formatUtcTime(selectedOrder.created_at)}</div>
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
          {selectedOrder.required_boosters > 1 && selectedOrder.status !== 'rolling' ? (
            <TeamPanel key={selectedOrder.id} order={selectedOrder} />
          ) : selectedOrder.status !== 'rolling' ? <GroupComposition
            orderBoosters={selectedOrder.order_boosters || []}
            requiredBoosters={selectedOrder.required_boosters || 1}
            assemblyStatus={selectedOrder.assembly_status}
            fallbackBoosterName={selectedOrder.booster_id ? 'You' : null}
            showPayouts={false}
          /> : null}
        </div>

        {/* Roll Section for Rolling Orders */}
        {selectedOrder.status === 'rolling' && (
          <div className="mt-6 p-4 bg-purple-500/10 border border-purple-500/30 rounded-lg">
            <h3 className="text-lg font-bold text-purple-400 mb-4 flex items-center gap-2">
              <span>{'\uD83C\uDFB2'}</span> Order Open for Roll
            </h3>

            {/* Payout Display — visible BEFORE rolling (AC #1) */}
            <div className="text-center mb-4">
              <div className="text-sm text-gray-400 mb-1">Your Payout</div>
              <div className="text-2xl font-bold text-green-400">
                {(() => {
                  const required = selectedOrder.required_boosters || 1
                  const payout = selectedOrder.my_payout ?? 0
                  return required > 1
                    ? `${formatQuotedGold(payout)} (${required} boosters split)`
                    : formatQuotedGold(payout)
                })()}
              </div>
            </div>

            {/* Roll Button / Result */}
            {(() => {
              const rollExpired = selectedOrder.roll_ends_at
                ? deadline(selectedOrder.roll_ends_at) < new Date()
                : true

              if (myRoll) {
                return (
                  <div className="text-center mb-4" data-testid="your-roll">
                    <div className="text-sm text-gray-400 mb-1">You Rolled</div>
                    <div className="text-4xl font-bold text-wow-gold">{myRoll.roll_value}</div>
                    {myRoll.role && <div className="text-sm font-medium mt-1">as {GAME_ROLE_LABELS[myRoll.role]}</div>}
                    <p className="text-sm text-gray-400 mt-2">Waiting for roll period to end...</p>
                  </div>
                )
              }

              if (rollExpired) {
                return (
                  <div className="text-center mb-4">
                    <p className="text-gray-400">Roll period has ended</p>
                  </div>
                )
              }

              return (
                <div role="group" aria-labelledby="roll-as" className="text-center mb-4">
                  <div id="roll-as" className="text-sm text-gray-400 mb-2">
                    {isRolling ? 'Rolling...' : 'Roll as'}
                  </div>
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                    {/* The leader takes a place of the team: the API refuses a role that it does not need. */}
                    {GAME_ROLES.filter(({ value }) => !selectedOrder.role_template_override || selectedOrder.role_template_override[value]).map(({ value, label }) => (
                      <button
                        key={value}
                        type="button"
                        onClick={() => onRoll?.(selectedOrder.id, value)}
                        disabled={isRolling}
                        className="py-3 px-2 rounded-lg font-bold transition-all
                          bg-purple-600 hover:bg-purple-500 disabled:opacity-50 disabled:cursor-not-allowed"
                      >
                        {label}
                      </button>
                    ))}
                  </div>
                </div>
              )
            })()}

            {/* Rolls Leaderboard */}
            {rollsLoading && (
              <div className="text-center text-sm text-gray-400 py-2">Loading rolls...</div>
            )}
            {!rollsLoading && allRolls && allRolls.length > 0 && (
              <div className="mt-4">
                <div className="text-sm text-gray-400 mb-2">
                  {allRolls.length} booster{allRolls.length !== 1 ? 's have' : ' has'} rolled
                </div>
                <div className="space-y-1">
                  {allRolls.map((roll, index) => (
                    <div
                      key={roll.id}
                      data-testid="roll-row"
                      className="flex items-center justify-between gap-2 p-2 rounded bg-midnight-void/50"
                    >
                      <div className="flex flex-wrap items-center gap-x-2 min-w-0">
                        <span className="text-sm text-gray-500">#{index + 1}</span>
                        <span className="font-medium [overflow-wrap:anywhere]">
                          {roll.booster_username || 'Anonymous'}
                        </span>
                        {roll.role && (
                          <span className="text-sm text-gray-400">{GAME_ROLE_LABELS[roll.role]}</span>
                        )}
                      </div>
                      <span
                        className={`font-bold ${
                          roll.booster_id === userId ? 'text-wow-gold' : 'text-gray-300'
                        }`}
                      >
                        {roll.roll_value}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}
            {!rollsLoading && (!allRolls || allRolls.length === 0) && (
              <div className="text-center text-sm text-gray-500 mt-2">
                No one has rolled yet
              </div>
            )}
          </div>
        )}
      </div>

      {/* Tracking Update Section - Only for assigned orders */}
      {selectedOrder.status === 'in_progress' && (
        <div className="card p-6">
          <h3 className="text-lg font-bold mb-4 flex items-center gap-2">
            <span>{'\uD83D\uDCCD'}</span> {movesStages ? 'Update Progress' : 'Progress'}
          </h3>
          {!movesStages && <p className="mb-4 text-sm text-gray-400">The leader of the team moves the stages.</p>}

          {/* Step Progress Timeline */}
          {(() => {
            if (trackingLoading) {
              return <p role="status" className="text-sm text-gray-400">Loading progress…</p>
            }
            const currentStepIndex = BOOST_STEPS.findIndex(
              (s) => s.value === tracking?.current_step
            )
            if (currentStepIndex < 0) {
              return <p role="alert" className="text-sm text-red-400">Progress unavailable. Refresh to try again.</p>
            }
            const nextStep = BOOST_STEPS[currentStepIndex + 1]
            const showAdvance = movesStages && nextStep && nextStep.value !== 'completed'

            return (
              <>
                <div className="space-y-2 mb-6">
                  {BOOST_STEPS.filter((s) => s.value !== 'completed').map((step, index) => {
                    const isCompleted = index < currentStepIndex
                    const isCurrent = index === currentStepIndex

                    return (
                      <div key={step.value} className={`flex items-center gap-3 p-3 rounded-lg ${
                        isCurrent ? 'bg-wow-gold/20 border border-wow-gold' :
                        isCompleted ? 'bg-green-500/10 border border-green-500/30' :
                        'bg-midnight-void/30 border border-gray-700/50'
                      }`}>
                        <span className="text-xl">{isCompleted ? '\u2705' : isCurrent ? step.icon : '\u26AA'}</span>
                        <div className="flex-1">
                          <div className={`font-medium ${isCurrent ? 'text-wow-gold' : isCompleted ? 'text-green-400' : 'text-gray-500'}`}>
                            {step.label}
                          </div>
                          <div className="text-xs text-gray-500">{step.description}</div>
                        </div>
                        {isCurrent && (
                          <span className="text-xs bg-wow-gold text-black px-2 py-1 rounded font-bold">CURRENT</span>
                        )}
                      </div>
                    )
                  })}
                </div>

                {/* Advance Button */}
                {showAdvance && (
                  <button
                    onClick={() => {
                      if (nextStep.value === 'waiting_completion') {
                        setShowStepConfirm(true)
                      } else {
                        updateTrackingMutation.mutate({ orderId: selectedOrder.id, step: nextStep.value })
                      }
                    }}
                    disabled={updateTrackingMutation.isPending}
                    className="w-full py-3 px-6 rounded-lg font-bold text-lg bg-wow-gold/90 hover:bg-wow-gold text-black transition-colors disabled:opacity-50"
                  >
                    {updateTrackingMutation.isPending ? 'Updating...' : `Advance to: ${nextStep.label}`}
                  </button>
                )}
              </>
            )
          })()}

          {tracking?.step_updated_at && (
            <div className="text-xs text-gray-500 mt-4 text-center">
              Last updated: {formatUtcTime(tracking.step_updated_at)}
            </div>
          )}
        </div>
      )}

      {/* Mark Complete Button — only at waiting_completion */}
      {tracking?.current_step === 'waiting_completion' &&
        selectedOrder.status === 'in_progress' &&
        movesStages && (
        <div className="card p-6">
          <button
            ref={completeButtonRef}
            onClick={() => setShowCompleteConfirm(true)}
            disabled={completePending}
            className="w-full py-4 px-6 rounded-lg font-bold text-lg bg-emerald-600 hover:bg-emerald-500 text-white transition-colors disabled:opacity-50"
          >
            {completePending ? 'Completing...' : 'Mark Order Complete'}
          </button>
          <p className="text-xs text-gray-500 mt-2 text-center">
            This will notify the customer and queue your payout for admin processing.
          </p>
        </div>
      )}

      {/* Screenshot Upload Section */}
      {selectedOrder.status === 'in_progress' && (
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

          {/* Caption input for pending upload */}
          {pendingUpload && (
            <div className="mb-4 p-3 bg-midnight-light rounded-lg border border-midnight-purple/30">
              <p className="text-sm text-gray-300 mb-2">Add a caption (optional):</p>
              <input
                type="text"
                value={captionInput}
                onChange={(e) => setCaptionInput(e.target.value)}
                placeholder="e.g. Boss kill screenshot"
                className="w-full px-3 py-2 bg-midnight-deep rounded border border-midnight-purple/20 text-white text-sm mb-2"
                maxLength={200}
                onKeyDown={(e) => { if (e.key === 'Enter') submitUpload() }}
                autoFocus
              />
              <div className="flex gap-2">
                <button onClick={submitUpload} className="btn-primary text-sm px-4 py-1.5">
                  Upload
                </button>
                <button onClick={() => setPendingUpload(null)} className="btn-secondary text-sm px-4 py-1.5">
                  Cancel
                </button>
              </div>
            </div>
          )}

          {/* Screenshots Grid */}
          {screenshots.length > 0 && (
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
              {screenshots.map((ss: any) => (
                <div key={ss.id} className="relative group">
                  <img
                    src={resolveUploadUrl(ss.image_url)}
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

      {/* Order Completion Confirmation Dialog */}
      {showCompleteConfirm && (
        <div
          className="fixed inset-0 bg-black/60 flex items-center justify-center z-50 p-4"
          onKeyDown={(e) => {
            if (e.key === 'Escape') {
              setShowCompleteConfirm(false)
              completeButtonRef.current?.focus()
            }
          }}
          role="dialog"
          aria-modal="true"
          tabIndex={-1}
          ref={(el) => el?.focus()}
        >
          <div className="card p-6 max-w-md w-full">
            <h3 className="text-lg font-bold text-emerald-400 mb-3">Complete This Order?</h3>
            <p className="text-sm text-gray-300 mb-6">
              The customer will be notified and your payout will be queued for admin processing.
              This action cannot be undone.
            </p>
            <div className="flex gap-3">
              <button
                onClick={() => {
                  setShowCompleteConfirm(false)
                  completeButtonRef.current?.focus()
                }}
                className="flex-1 py-2 px-4 rounded-lg border border-gray-600 text-gray-300 hover:bg-gray-700 transition-colors"
              >
                Cancel
              </button>
              <button
                onClick={() => {
                  setShowCompleteConfirm(false)
                  onComplete?.(selectedOrder.id)
                }}
                className="flex-1 py-2 px-4 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white font-medium transition-colors"
              >
                Complete Order
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Step Completion Confirmation Dialog */}
      {showStepConfirm && (
        <div
          className="fixed inset-0 bg-black/60 flex items-center justify-center z-50 p-4"
          onKeyDown={(e) => { if (e.key === 'Escape') setShowStepConfirm(false) }}
          role="dialog"
          aria-modal="true"
          tabIndex={-1}
          ref={(el) => el?.focus()}
        >
          <div className="card p-6 max-w-md w-full">
            <h3 className="text-lg font-bold text-wow-gold mb-3">Mark as Ready for Completion?</h3>
            <p className="text-sm text-gray-300 mb-6">
              This signals that the boost is finished and ready for admin review.
              Make sure all objectives are completed before proceeding.
            </p>
            <div className="flex gap-3">
              <button
                onClick={() => setShowStepConfirm(false)}
                className="flex-1 py-2 px-4 rounded-lg border border-gray-600 text-gray-300 hover:bg-gray-700 transition-colors"
              >
                Cancel
              </button>
              <button
                onClick={() => {
                  updateTrackingMutation.mutate({ orderId: selectedOrder.id, step: 'waiting_completion' })
                  setShowStepConfirm(false)
                }}
                disabled={updateTrackingMutation.isPending}
                className="flex-1 py-2 px-4 rounded-lg bg-wow-gold/90 hover:bg-wow-gold text-black font-medium transition-colors disabled:opacity-50"
              >
                {updateTrackingMutation.isPending ? 'Updating...' : 'Confirm'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
