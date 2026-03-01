import { useQuery } from '@tanstack/react-query'
import { customerExperienceApi, LiveTracking } from '../services/api'

interface LiveTrackerProps {
  orderId: string
  orderStatus: string
  isWsConnected?: boolean
}

const STEP_ICONS: Record<string, string> = {
  waiting: '⏳',
  preparing: '⚙️',
  in_progress: '🎮',
  final_stage: '🏁',
  wrapping_up: '✨',
  completed: '🏆',
}

export default function LiveTracker({ orderId, orderStatus, isWsConnected = false }: LiveTrackerProps) {
  const { data, isLoading } = useQuery({
    queryKey: ['tracking', orderId],
    queryFn: () => customerExperienceApi.getTracking(orderId),
    enabled: orderStatus === 'in_progress',
    refetchInterval: isWsConnected ? false : 15000,
  })

  const { data: etaData } = useQuery({
    queryKey: ['eta', orderId],
    queryFn: () => customerExperienceApi.getETA(orderId),
    enabled: orderStatus === 'in_progress',
    refetchInterval: isWsConnected ? false : 30000,
  })

  if (orderStatus !== 'in_progress') return null
  if (isLoading) {
    return (
      <div className="card p-6 animate-pulse">
        <div className="h-6 bg-gray-700 rounded w-1/3 mb-4"></div>
        <div className="h-4 bg-gray-700 rounded w-2/3"></div>
      </div>
    )
  }

  const tracking: LiveTracking | undefined = data?.data
  const eta = etaData?.data

  if (!tracking) return null

  const steps = ['waiting', 'preparing', 'in_progress', 'final_stage', 'wrapping_up', 'completed']
  const currentStepIndex = steps.indexOf(tracking.current_step || 'waiting')

  const formatTime = (dateString: string | null) => {
    if (!dateString) return 'N/A'
    return new Date(dateString).toLocaleTimeString('en-US', {
      hour: '2-digit',
      minute: '2-digit',
    })
  }

  return (
    <div className="card p-6">
      <div className="flex items-center justify-between mb-6">
        <h3 className="text-lg font-bold flex items-center gap-2">
          <span className="text-2xl">{STEP_ICONS[tracking.current_step || 'waiting']}</span>
          Live Tracking
          <span className={`w-2 h-2 rounded-full ${isWsConnected ? 'bg-green-400' : 'bg-yellow-400 animate-pulse'}`} />
          {!isWsConnected && (
            <span className="text-xs text-yellow-400 font-normal">Updates may be delayed</span>
          )}
        </h3>
        {eta?.progress_percent !== null && eta?.progress_percent !== undefined && (
          <span className="text-wow-gold font-bold">{eta.progress_percent}% Complete</span>
        )}
      </div>

      {/* Current Status */}
      <div className="bg-midnight-void/50 rounded-lg p-4 mb-6">
        <div className="text-xl font-bold text-wow-gold mb-1">{tracking.step_name}</div>
        <div className="text-gray-400">{tracking.step_description}</div>
        {tracking.step_updated_at && (
          <div className="text-xs text-gray-500 mt-2">
            Updated at {formatTime(tracking.step_updated_at)}
          </div>
        )}
      </div>

      {/* Step Progress */}
      <div className="mb-6">
        <div className="flex justify-between items-center mb-2">
          {steps.slice(0, -1).map((step, index) => {
            const isActive = index <= currentStepIndex
            const isCurrent = index === currentStepIndex
            return (
              <div key={step} className="flex flex-col items-center flex-1">
                <div
                  className={`w-8 h-8 rounded-full flex items-center justify-center text-sm transition-all ${
                    isActive
                      ? 'bg-wow-gold text-black'
                      : 'bg-gray-700 text-gray-500'
                  } ${isCurrent ? 'ring-2 ring-wow-gold ring-offset-2 ring-offset-wow-card scale-110' : ''}`}
                >
                  {STEP_ICONS[step]}
                </div>
              </div>
            )
          })}
        </div>
        <div className="h-2 bg-gray-700 rounded-full overflow-hidden">
          <div
            className="h-full bg-gradient-to-r from-wow-gold to-yellow-400 transition-all duration-500"
            style={{ width: `${((currentStepIndex + 1) / steps.length) * 100}%` }}
          />
        </div>
      </div>

      {/* ETA Section */}
      {eta && eta.estimated_completion && (
        <div className="grid grid-cols-2 gap-4 pt-4 border-t border-gray-700">
          <div>
            <div className="text-gray-400 text-sm">Started At</div>
            <div className="font-medium">{formatTime(eta.started_at)}</div>
          </div>
          <div>
            <div className="text-gray-400 text-sm">Est. Completion</div>
            <div className="font-medium text-wow-gold">{formatTime(eta.estimated_completion)}</div>
          </div>
          {eta.remaining_minutes !== null && eta.remaining_minutes > 0 && (
            <div className="col-span-2">
              <div className="text-gray-400 text-sm">Time Remaining</div>
              <div className="font-medium text-green-400">
                ~{eta.remaining_minutes} minute{eta.remaining_minutes !== 1 ? 's' : ''}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
