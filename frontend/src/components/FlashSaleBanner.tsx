import { useState, useEffect } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { marketingApi, FlashSale } from '../services/api'

function CountdownTimer({ endTime }: { endTime: string }) {
  const [timeLeft, setTimeLeft] = useState<{ hours: number; minutes: number; seconds: number }>({ hours: 0, minutes: 0, seconds: 0 })

  useEffect(() => {
    const calculateTimeLeft = () => {
      const end = new Date(endTime).getTime()
      const now = Date.now()
      const diff = end - now

      if (diff <= 0) {
        return { hours: 0, minutes: 0, seconds: 0 }
      }

      return {
        hours: Math.floor(diff / (1000 * 60 * 60)),
        minutes: Math.floor((diff % (1000 * 60 * 60)) / (1000 * 60)),
        seconds: Math.floor((diff % (1000 * 60)) / 1000),
      }
    }

    setTimeLeft(calculateTimeLeft())
    const timer = setInterval(() => {
      setTimeLeft(calculateTimeLeft())
    }, 1000)

    return () => clearInterval(timer)
  }, [endTime])

  return (
    <div className="flex items-center gap-1 font-mono text-lg">
      <div className="bg-black/30 rounded px-2 py-1">
        {String(timeLeft.hours).padStart(2, '0')}
      </div>
      <span>:</span>
      <div className="bg-black/30 rounded px-2 py-1">
        {String(timeLeft.minutes).padStart(2, '0')}
      </div>
      <span>:</span>
      <div className="bg-black/30 rounded px-2 py-1">
        {String(timeLeft.seconds).padStart(2, '0')}
      </div>
    </div>
  )
}

function FlashSaleBanner() {
  const { data, isLoading } = useQuery({
    queryKey: ['flashSales', 'homepage'],
    queryFn: () => marketingApi.getFlashSales(true),
    refetchInterval: 60000, // Refetch every minute
  })

  if (isLoading || !data?.data?.flash_sales?.length) {
    return null
  }

  const sale: FlashSale = data.data.flash_sales[0] // Show the highest priority sale

  return (
    <div className="relative overflow-hidden rounded-lg bg-gradient-to-r from-red-600 via-orange-500 to-yellow-500 p-4 mb-8">
      {/* Animated background effect */}
      <div className="absolute inset-0 bg-gradient-to-r from-transparent via-white/10 to-transparent animate-shimmer" />

      <div className="relative flex flex-col md:flex-row items-center justify-between gap-4">
        {/* Sale info */}
        <div className="flex items-center gap-4">
          <div className="text-4xl animate-pulse">
            {sale.discount_type === 'percentage' ? '' : ''}
          </div>
          <div>
            <div className="flex items-center gap-2">
              <span className="text-2xl font-bold text-white">FLASH SALE</span>
              <span className="bg-white text-red-600 px-2 py-0.5 rounded-full text-sm font-bold animate-pulse">
                {sale.discount_type === 'percentage' ? `${sale.discount_value}% OFF` : `${sale.discount_value.toLocaleString()}g OFF`}
              </span>
            </div>
            <p className="text-white/90 text-sm mt-1">
              {sale.name}{sale.description && ` - ${sale.description}`}
            </p>
            {sale.applies_to === 'category' && (
              <span className="text-white/80 text-xs">
                Applies to: {sale.category?.replace('_', ' ').toUpperCase()}
              </span>
            )}
          </div>
        </div>

        {/* Countdown */}
        <div className="flex flex-col items-center">
          <span className="text-white/80 text-xs mb-1">Ends in:</span>
          <CountdownTimer endTime={sale.ends_at} />
        </div>

        {/* CTA */}
        <Link
          to="/services"
          className="bg-white text-red-600 font-bold px-6 py-2 rounded-lg hover:bg-yellow-100 transition-colors shadow-lg"
        >
          Shop Now
        </Link>
      </div>
    </div>
  )
}

export default FlashSaleBanner
