import { useQuery } from '@tanstack/react-query'
import { customerApi, OrderProgress } from '../services/api'

interface OrderTimelineProps {
  orderId: string
  orderStatus: string
  createdAt: string
  completedAt?: string | null
}

const statusSteps = [
  { key: 'pending', label: 'Order Created', icon: '📝' },
  { key: 'confirmed', label: 'Payment Confirmed', icon: '✅' },
  { key: 'in_progress', label: 'In Progress', icon: '🔄' },
  { key: 'completed', label: 'Completed', icon: '🎉' },
]

function OrderTimeline({ orderId, orderStatus, createdAt, completedAt }: OrderTimelineProps) {
  const { data: progressUpdates } = useQuery({
    queryKey: ['order-progress', orderId],
    queryFn: async () => {
      const res = await customerApi.getOrderProgress(orderId)
      return res.data as OrderProgress[]
    },
    enabled: orderStatus === 'in_progress',
  })

  const getStatusIndex = (status: string) => {
    const index = statusSteps.findIndex((s) => s.key === status)
    return index >= 0 ? index : 0
  }

  const currentIndex = getStatusIndex(orderStatus)

  const formatDate = (dateString: string) => {
    return new Date(dateString).toLocaleDateString('en-US', {
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    })
  }

  return (
    <div className="card">
      <h3 className="text-lg font-bold mb-6">Order Timeline</h3>

      {/* Status Steps */}
      <div className="relative">
        {/* Progress Line */}
        <div className="absolute left-4 top-0 bottom-0 w-0.5 bg-gray-700" />
        <div
          className="absolute left-4 top-0 w-0.5 bg-wow-gold transition-all duration-500"
          style={{
            height: `${(currentIndex / (statusSteps.length - 1)) * 100}%`,
          }}
        />

        {/* Steps */}
        <div className="space-y-6">
          {statusSteps.map((step, index) => {
            const isComplete = index <= currentIndex
            const isCurrent = index === currentIndex

            return (
              <div key={step.key} className="flex items-start space-x-4 relative">
                <div
                  className={`w-8 h-8 rounded-full flex items-center justify-center text-lg z-10 ${
                    isComplete
                      ? 'bg-wow-gold text-black'
                      : 'bg-gray-700 text-gray-400'
                  } ${isCurrent ? 'ring-2 ring-wow-gold ring-offset-2 ring-offset-gray-900' : ''}`}
                >
                  {step.icon}
                </div>
                <div className="flex-1 pt-1">
                  <div className={`font-medium ${isComplete ? 'text-white' : 'text-gray-500'}`}>
                    {step.label}
                  </div>
                  {step.key === 'pending' && (
                    <div className="text-sm text-gray-400">{formatDate(createdAt)}</div>
                  )}
                  {step.key === 'completed' && completedAt && (
                    <div className="text-sm text-gray-400">{formatDate(completedAt)}</div>
                  )}
                </div>
              </div>
            )
          })}
        </div>
      </div>

      {/* Progress Updates */}
      {progressUpdates && progressUpdates.length > 0 && (
        <div className="mt-8 pt-6 border-t border-gray-700">
          <h4 className="text-sm font-bold text-gray-400 mb-4">Progress Updates</h4>
          <div className="space-y-4">
            {progressUpdates.map((update) => (
              <div key={update.id} className="bg-gray-800 rounded-lg p-4">
                <div className="flex items-start justify-between">
                  <div className="flex-1">
                    <div className="text-sm text-gray-400 mb-1">
                      {update.booster_name} • {formatDate(update.created_at)}
                    </div>
                    <p className="text-white">{update.message}</p>
                  </div>
                  {update.progress_percent !== null && (
                    <div className="ml-4">
                      <div className="text-2xl font-bold text-wow-gold">
                        {update.progress_percent}%
                      </div>
                    </div>
                  )}
                </div>
                {update.progress_percent !== null && (
                  <div className="mt-3">
                    <div className="h-2 bg-gray-700 rounded-full overflow-hidden">
                      <div
                        className="h-full bg-wow-gold transition-all duration-500"
                        style={{ width: `${update.progress_percent}%` }}
                      />
                    </div>
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

export default OrderTimeline
