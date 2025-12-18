import { useState, useRef } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { gamificationApi, SpinPrizeInfo } from '../services/api'

// Default prizes for display
const defaultPrizes: SpinPrizeInfo[] = [
  { name: 'Better Luck', description: 'No prize', icon: '😢', weight: 25, value: 0, color: '#6B7280' },
  { name: '500 Gold', description: '500g credit', icon: '🪙', weight: 20, value: 500, color: '#F59E0B' },
  { name: '1,000 Gold', description: '1,000g credit', icon: '💰', weight: 15, value: 1000, color: '#F59E0B' },
  { name: '2,500 Gold', description: '2,500g credit', icon: '💎', weight: 8, value: 2500, color: '#3B82F6' },
  { name: '5,000 Gold', description: '5,000g credit', icon: '👑', weight: 3, value: 5000, color: '#A855F7' },
  { name: '5% Off', description: '5% discount', icon: '🏷️', weight: 12, value: 5, color: '#22C55E' },
  { name: '10% Off', description: '10% discount', icon: '🎫', weight: 7, value: 10, color: '#22C55E' },
  { name: '15% Off', description: '15% discount', icon: '🎟️', weight: 3, value: 15, color: '#10B981' },
  { name: 'Free Spin', description: 'Another chance!', icon: '🎰', weight: 5, value: 1, color: '#EC4899' },
  { name: 'Badge Boost', description: 'Double progress', icon: '⚡', weight: 2, value: 2, color: '#8B5CF6' },
]

interface SpinWheelProps {
  orderId?: string
  spinType?: 'token' | 'order_completion'
}

function SpinWheel({ orderId, spinType = 'token' }: SpinWheelProps) {
  const queryClient = useQueryClient()
  const [isSpinning, setIsSpinning] = useState(false)
  const [rotation, setRotation] = useState(0)
  const [result, setResult] = useState<{ prize: string; info: SpinPrizeInfo } | null>(null)
  const wheelRef = useRef<HTMLDivElement>(null)

  const { data: spinsData } = useQuery({
    queryKey: ['availableSpins'],
    queryFn: () => gamificationApi.getAvailableSpins(),
  })

  const { data: prizesData } = useQuery({
    queryKey: ['spinPrizes'],
    queryFn: () => gamificationApi.getSpinPrizes(),
  })

  const spinMutation = useMutation({
    mutationFn: () => gamificationApi.spin(spinType, orderId),
    onSuccess: (response) => {
      const prizeIndex = prizes.findIndex(p => p.name === response.data.prize_info.name)
      const segmentAngle = 360 / prizes.length
      const targetAngle = -(prizeIndex * segmentAngle) - segmentAngle / 2

      // Add multiple full rotations + target angle
      const fullRotations = 5 * 360
      const newRotation = rotation + fullRotations + targetAngle - (rotation % 360)

      setRotation(newRotation)

      // Show result after spin animation
      setTimeout(() => {
        setResult({ prize: response.data.prize, info: response.data.prize_info })
        setIsSpinning(false)
        queryClient.invalidateQueries({ queryKey: ['availableSpins'] })
        queryClient.invalidateQueries({ queryKey: ['dailyRewards'] })
        queryClient.invalidateQueries({ queryKey: ['gamificationSummary'] })
      }, 5000)
    },
    onError: () => {
      setIsSpinning(false)
    },
  })

  const prizes = prizesData?.data?.prizes || defaultPrizes
  const availableSpins = spinsData?.data?.spin_tokens || 0

  const handleSpin = () => {
    if (isSpinning || (spinType === 'token' && availableSpins <= 0)) return
    setIsSpinning(true)
    setResult(null)
    spinMutation.mutate()
  }

  const segmentAngle = 360 / prizes.length

  return (
    <div className="card">
      <div className="flex items-center justify-between mb-4">
        <h2 className="text-xl font-bold">Spin the Wheel</h2>
        {spinType === 'token' && (
          <div className="flex items-center gap-2">
            <span className="text-2xl">🎰</span>
            <span className="font-bold text-purple-400">{availableSpins} spins available</span>
          </div>
        )}
      </div>

      <div className="relative flex flex-col items-center">
        {/* Wheel container */}
        <div className="relative w-72 h-72 sm:w-80 sm:h-80">
          {/* Pointer */}
          <div className="absolute top-0 left-1/2 -translate-x-1/2 -translate-y-2 z-10">
            <div className="w-0 h-0 border-l-[15px] border-r-[15px] border-t-[25px] border-l-transparent border-r-transparent border-t-wow-gold" />
          </div>

          {/* Wheel */}
          <div
            ref={wheelRef}
            className="w-full h-full rounded-full border-4 border-wow-gold overflow-hidden shadow-2xl"
            style={{
              transform: `rotate(${rotation}deg)`,
              transition: isSpinning ? 'transform 5s cubic-bezier(0.17, 0.67, 0.12, 0.99)' : 'none',
            }}
          >
            <svg viewBox="0 0 100 100" className="w-full h-full">
              {prizes.map((prize, index) => {
                const startAngle = index * segmentAngle
                const endAngle = startAngle + segmentAngle
                const startRad = (startAngle - 90) * Math.PI / 180
                const endRad = (endAngle - 90) * Math.PI / 180

                const x1 = 50 + 50 * Math.cos(startRad)
                const y1 = 50 + 50 * Math.sin(startRad)
                const x2 = 50 + 50 * Math.cos(endRad)
                const y2 = 50 + 50 * Math.sin(endRad)

                const largeArc = segmentAngle > 180 ? 1 : 0

                const midRad = ((startAngle + endAngle) / 2 - 90) * Math.PI / 180
                const textX = 50 + 35 * Math.cos(midRad)
                const textY = 50 + 35 * Math.sin(midRad)
                const textRotation = (startAngle + endAngle) / 2

                return (
                  <g key={index}>
                    <path
                      d={`M 50 50 L ${x1} ${y1} A 50 50 0 ${largeArc} 1 ${x2} ${y2} Z`}
                      fill={prize.color}
                      stroke="#1F2937"
                      strokeWidth="0.5"
                    />
                    <text
                      x={textX}
                      y={textY}
                      textAnchor="middle"
                      dominantBaseline="middle"
                      transform={`rotate(${textRotation}, ${textX}, ${textY})`}
                      className="text-[6px] font-bold fill-white"
                    >
                      {prize.icon}
                    </text>
                  </g>
                )
              })}
              {/* Center circle */}
              <circle cx="50" cy="50" r="8" fill="#1F2937" stroke="#F59E0B" strokeWidth="2" />
            </svg>
          </div>
        </div>

        {/* Spin button */}
        <button
          onClick={handleSpin}
          disabled={isSpinning || (spinType === 'token' && availableSpins <= 0)}
          className={`
            mt-6 px-8 py-3 text-lg font-bold rounded-lg transition-all
            ${isSpinning ? 'bg-gray-600 cursor-not-allowed' : ''}
            ${!isSpinning && (spinType !== 'token' || availableSpins > 0)
              ? 'bg-gradient-to-r from-purple-600 to-pink-600 hover:from-purple-500 hover:to-pink-500 shadow-lg hover:shadow-purple-500/50'
              : 'bg-gray-600 cursor-not-allowed'}
          `}
        >
          {isSpinning ? 'Spinning...' : spinType === 'order_completion' ? 'Spin for Free!' : 'SPIN!'}
        </button>

        {/* Result display */}
        {result && (
          <div className={`
            mt-6 p-4 rounded-lg text-center animate-bounce
            ${result.info.name === 'Better Luck Next Time' ? 'bg-gray-700' : 'bg-gradient-to-r from-purple-600/30 to-pink-600/30 border border-purple-500'}
          `}>
            <span className="text-4xl">{result.info.icon}</span>
            <h3 className="text-xl font-bold mt-2">{result.info.name}</h3>
            <p className="text-gray-300">{result.info.description}</p>
          </div>
        )}
      </div>

      {/* Prize legend */}
      <div className="mt-6 pt-4 border-t border-gray-700">
        <h3 className="text-sm font-bold mb-2 text-gray-400">Possible Prizes:</h3>
        <div className="grid grid-cols-2 sm:grid-cols-5 gap-2">
          {prizes.slice(0, 5).map((prize, index) => (
            <div key={index} className="flex items-center gap-1 text-xs">
              <span>{prize.icon}</span>
              <span className="text-gray-400">{prize.name}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}

export default SpinWheel
