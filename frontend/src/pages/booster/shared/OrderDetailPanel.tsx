import StatusBadge from '../../../components/ui/StatusBadge'
import { counted, orderPrice, payoutEach } from '../../../utils/format'
import { useRef, useState } from 'react'
import { Camera, Circle, CircleCheck, CircleDot, Dices, ListChecks, Upload } from 'lucide-react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import TeamPanel from './TeamPanel'
import { useUpdateStage } from './useUpdateStage'
import { useScreenshots, useUploadScreenshot } from '../../../hooks/useScreenshots'
import { FailedQuery } from '../../../components/ui/QueryError'
import { apiReason } from '../../../utils/apiError'
import { customerExperienceApi, ordersApi, Order, OrderRoll, LiveTracking } from '../../../services/api'
import GroupComposition from '../../../components/GroupComposition'
import { BOOST_STEPS } from './boosterHelpers'
import { formatLocalTime } from '../../../utils/orderTime'
import RollCountdown, { deadline } from './RollCountdown'
import ScreenshotGrid from '../../../components/ScreenshotGrid'
import { GAME_ROLES, GAME_ROLE_LABELS, GameRole } from '../../../utils/wow-constants'
import { soldAs } from '../../../utils/status'

const MAX_SCREENSHOT_SIZE = 10 * 1024 * 1024

interface OrderDetailPanelProps {
  selectedOrder: Order
  userId: string
}

/** An order for a booster, with what they can do with it now: roll for it, move its stages, add pictures and complete it. */
export default function OrderDetailPanel({ selectedOrder, userId }: OrderDetailPanelProps) {
  const queryClient = useQueryClient()
  const isPlaying = selectedOrder.status === 'in_progress'

  const rollsQuery = useQuery({
    queryKey: ['rolls', selectedOrder.id],
    queryFn: () => ordersApi.getRolls(selectedOrder.id),
    enabled: selectedOrder.status === 'rolling',
    refetchInterval: 5000,
  })
  const allRolls: OrderRoll[] = rollsQuery.data?.data || []
  const myRoll = allRolls.find((roll) => roll.booster_id === userId)
  const { mutate: roll, isPending: isRolling } = useMutation({
    mutationFn: (role: GameRole) => ordersApi.roll(selectedOrder.id, role),
    onSuccess: (response, role) => {
      toast.success(`You rolled ${response.data.roll_value} as ${GAME_ROLE_LABELS[role]}!`)
      // The answer has the whole list: if the next one fails, the buttons must not come back for a second roll.
      queryClient.setQueryData(['rolls', selectedOrder.id], { ...response, data: response.data.current_rolls })
      queryClient.invalidateQueries({ queryKey: ['rolls', selectedOrder.id] })
      queryClient.invalidateQueries({ queryKey: ['rolling-orders'] })
    },
    onError: (error) => toast.error(apiReason(error, 'Failed to roll')),
  })

  const trackingQuery = useQuery({
    queryKey: ['tracking', selectedOrder.id],
    queryFn: () => customerExperienceApi.getTracking(selectedOrder.id),
    enabled: isPlaying,
  })
  const tracking: LiveTracking | undefined = trackingQuery.data?.data
  const { screenshots, renew: renewScreenshots } = useScreenshots(selectedOrder.id, isPlaying)
  const updateTrackingMutation = useUpdateStage()
  const uploadScreenshotMutation = useUploadScreenshot()
  const { mutate: complete, isPending: completePending } = useMutation({
    mutationFn: () => ordersApi.complete(selectedOrder.id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['booster-orders'] })
      queryClient.invalidateQueries({ queryKey: ['tracking', selectedOrder.id] })
      toast.success('Order marked as completed! Payout has been queued.')
    },
    onError: (error) => toast.error(apiReason(error, 'Failed to complete order')),
  })

  const fileInputRef = useRef<HTMLInputElement>(null)
  const completeButtonRef = useRef<HTMLButtonElement>(null)
  const [showStepConfirm, setShowStepConfirm] = useState(false)
  const [showCompleteConfirm, setShowCompleteConfirm] = useState(false)
  const [pendingUpload, setPendingUpload] = useState<{ orderId: string; file: File } | null>(null)
  const [captionInput, setCaptionInput] = useState('')
  // The rest of the team reads the stages and adds screenshots.
  const movesStages = selectedOrder.booster_id === userId

  const handleFileUpload = (orderId: string, file: File) => {
    if (file.size > MAX_SCREENSHOT_SIZE) {
      toast.error('This picture is too big: 10 MB at most')
      return
    }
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
          <div className="min-w-0 break-words">
            <h2 className="text-xl font-bold text-wow-gold">{selectedOrder.order_number}</h2>
            <p className="text-gray-400">{soldAs(selectedOrder)}</p>
          </div>
          <StatusBadge status={selectedOrder.status} size="md" />
        </div>

        <div className="grid grid-cols-2 gap-4 text-sm [&_.font-medium]:break-words">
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
            <span className="text-gray-500">Your Payout:</span>
            <div className="font-medium text-green-400">
              {payoutEach(selectedOrder.my_payout ?? 0, selectedOrder.required_boosters)}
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
            <div className="font-medium">{formatLocalTime(selectedOrder.created_at)}</div>
          </div>
          {selectedOrder.notes && (
            <div className="col-span-2">
              <span className="text-gray-500">Notes:</span>
              <div className="mt-1 p-3 bg-midnight-void/50 rounded text-gray-300 break-words">
                {selectedOrder.notes}
              </div>
            </div>
          )}
        </div>

        {/* The team, or the booster */}
        <div className="mt-6 pt-4 border-t border-gray-700">
          {selectedOrder.required_boosters > 1 && selectedOrder.status !== 'rolling' ? (
            <TeamPanel key={selectedOrder.id} order={selectedOrder} />
          ) : selectedOrder.status !== 'rolling' ? <GroupComposition
            orderBoosters={selectedOrder.order_boosters || []}
            fallbackBoosterName={selectedOrder.booster_id ? 'You' : null}
          /> : null}
        </div>

        {/* Roll Section for Rolling Orders */}
        {selectedOrder.status === 'rolling' && (
          <div className="mt-6 p-4 bg-purple-500/10 border border-purple-500/30 rounded-lg">
            <h3 className="text-lg font-bold text-purple-400 mb-4 flex items-center gap-2">
              <Dices size={20} aria-hidden="true" /> Order Open for Roll
            </h3>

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
                        onClick={() => roll(value)}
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
            {rollsQuery.isLoading && (
              <div className="text-center text-sm text-gray-400 py-2">Loading rolls...</div>
            )}
            {rollsQuery.isLoadingError && <FailedQuery query={rollsQuery} what="the rolls" />}
            {allRolls.length > 0 && (
              <div className="mt-4">
                <div className="text-sm text-gray-400 mb-2">
                  {counted(allRolls.length, 'booster has', 'boosters have')} rolled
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
            {rollsQuery.isSuccess && allRolls.length === 0 && (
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
            <ListChecks size={20} className="text-gray-400" aria-hidden="true" /> {movesStages ? 'Update Progress' : 'Progress'}
          </h3>
          {!movesStages && <p className="mb-4 text-sm text-gray-400">The leader of the team moves the stages.</p>}

          {/* Step Progress Timeline */}
          {(() => {
            if (trackingQuery.isLoading) return <p role="status" className="text-sm text-gray-400">Loading progress...</p>
            const currentStepIndex = BOOST_STEPS.findIndex(
              (s) => s.value === tracking?.current_step
            )
            if (currentStepIndex < 0) {
              return <FailedQuery query={trackingQuery} what="the progress of this order" />
            }
            const nextStep = BOOST_STEPS[currentStepIndex + 1]
            const showAdvance = movesStages && nextStep && nextStep.value !== 'completed'

            return (
              <>
                <div className="space-y-2 mb-6">
                  {BOOST_STEPS.filter((s) => s.value !== 'completed').map((step, index) => {
                    const isCompleted = index < currentStepIndex
                    const isCurrent = index === currentStepIndex
                    const Mark = isCompleted ? CircleCheck : isCurrent ? CircleDot : Circle

                    return (
                      <div key={step.value} aria-current={isCurrent ? 'step' : undefined} className={`flex items-center gap-3 p-3 rounded-lg ${
                        isCurrent ? 'bg-wow-gold/20 border border-wow-gold' :
                        isCompleted ? 'bg-green-500/10 border border-green-500/30' :
                        'bg-midnight-void/30 border border-gray-700/50'
                      }`}>
                        <Mark size={20} className={`shrink-0 ${isCurrent ? 'text-wow-gold' : isCompleted ? 'text-green-400' : 'text-gray-500'}`} aria-hidden="true" />
                        <div className="flex-1">
                          <div className={`font-medium ${isCurrent ? 'text-wow-gold' : isCompleted ? 'text-green-400' : 'text-gray-500'}`}>
                            {/* The colour and the drawing say it to who sees them */}
                            {isCompleted && <span className="sr-only">Done: </span>}{step.label}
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
              Last updated: {formatLocalTime(tracking.step_updated_at)}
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
            <Camera size={20} className="text-gray-400" aria-hidden="true" /> Screenshots ({screenshots.length}/20)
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
                e.target.value = ''  // or the same file could not be chosen again after a refusal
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
                  <Upload size={18} aria-hidden="true" /> Upload Screenshot
                </>
              )}
            </label>
            <p className="text-xs text-gray-500 mt-2 text-center">
              Max 10 MB per image. The customer sees it here and in Discord.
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
            <ScreenshotGrid screenshots={screenshots} renew={renewScreenshots} />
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
                  complete()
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
