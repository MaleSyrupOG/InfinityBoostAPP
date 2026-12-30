import { formatGold, formatPercent } from '../utils/format'
import { useState, useEffect } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'
import { marketingApi, SeasonalEvent } from '../services/api'
import { deadline } from '../pages/booster/shared/RollCountdown'

function CountdownTimer({ endTime }: { endTime: string }) {
  const [timeLeft, setTimeLeft] = useState({
    days: 0,
    hours: 0,
    minutes: 0,
    seconds: 0,
  })

  useEffect(() => {
    const calculateTimeLeft = () => {
      const end = deadline(endTime).getTime()
      const now = Date.now()
      const diff = end - now

      if (diff <= 0) {
        return { days: 0, hours: 0, minutes: 0, seconds: 0 }
      }

      return {
        days: Math.floor(diff / (1000 * 60 * 60 * 24)),
        hours: Math.floor((diff % (1000 * 60 * 60 * 24)) / (1000 * 60 * 60)),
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
    <div className="flex items-center gap-2 text-sm">
      {timeLeft.days > 0 && (
        <div className="bg-black/30 rounded px-2 py-1">
          <span className="font-bold">{timeLeft.days}</span>
          <span className="text-xs ml-1 opacity-80">{timeLeft.days === 1 ? 'day' : 'days'}</span>
        </div>
      )}
      <div className="bg-black/30 rounded px-2 py-1 font-mono">
        {String(timeLeft.hours).padStart(2, '0')}:
        {String(timeLeft.minutes).padStart(2, '0')}:
        {String(timeLeft.seconds).padStart(2, '0')}
      </div>
    </div>
  )
}

function SeasonalEventBanner() {
  const { data, isLoading } = useQuery({
    queryKey: ['seasonalEvents'],
    queryFn: () => marketingApi.getActiveEvents(),
    refetchInterval: 60000,
  })

  if (isLoading || !data?.data?.events?.length) {
    return null
  }

  const event: SeasonalEvent = data.data.events[0] // Show the first active event

  const getThemeGradient = (theme: string) => {
    switch (theme) {
      case 'winter':
        return 'from-blue-600 via-cyan-500 to-blue-400'
      case 'halloween':
        return 'from-orange-600 via-purple-600 to-black'
      case 'anniversary':
        return 'from-wow-gold via-yellow-500 to-amber-600'
      case 'patch':
        return 'from-green-600 via-teal-500 to-cyan-500'
      case 'christmas':
        return 'from-red-600 via-green-600 to-red-500'
      default:
        return 'from-purple-600 via-pink-500 to-red-500'
    }
  }

  const getThemeIcon = (theme: string) => {
    switch (theme) {
      case 'winter':
        return '❄️'
      case 'halloween':
        return '🎃'
      case 'anniversary':
        return '🎂'
      case 'patch':
        return '⚔️'
      case 'christmas':
        return '🎄'
      default:
        return '🎉'
    }
  }

  return (
    <div
      className={`relative overflow-hidden rounded-lg bg-gradient-to-r ${getThemeGradient(event.theme)} p-4 mb-8`}
      style={event.theme_colors ? {
        background: `linear-gradient(to right, ${event.theme_colors.primary || '#7C3AED'}, ${event.theme_colors.secondary || '#EC4899'}, ${event.theme_colors.accent || '#EF4444'})`
      } : undefined}
    >
      {/* Banner image if available */}
      {event.banner_image_url && (
        <div
          className="absolute inset-0 bg-cover bg-center opacity-30"
          style={{ backgroundImage: `url(${event.banner_image_url})` }}
        />
      )}

      <div className="relative flex flex-col md:flex-row items-center justify-between gap-4">
        {/* Event info */}
        <div className="flex items-center gap-4">
          <div className="text-4xl">
            {getThemeIcon(event.theme)}
          </div>
          <div>
            <div className="flex items-center gap-2 flex-wrap">
              <span className="text-2xl font-bold text-white">{event.name}</span>
              {event.global_discount_value && (
                <span className="bg-white/20 backdrop-blur-sm px-2 py-0.5 rounded-full text-sm font-bold text-white">
                  {event.global_discount_type === 'percentage'
                    ? `${formatPercent(event.global_discount_value)} OFF ALL`
                    : `${formatGold(event.global_discount_value)} OFF`}
                </span>
              )}
            </div>
            <p className="text-white/90 text-sm mt-1 max-w-md">
              {event.description}
            </p>
          </div>
        </div>

        {/* Countdown and CTA */}
        <div className="flex flex-col items-center gap-2">
          <span className="text-white/80 text-xs">Event ends in:</span>
          <CountdownTimer endTime={event.ends_at} />

          {/* Rewards preview */}
          {event.rewards.length > 0 && (
            <div className="flex gap-1 mt-2">
              {event.rewards.slice(0, 3).map((reward) => (
                <span
                  key={reward.id}
                  className="bg-white/20 backdrop-blur-sm rounded-full px-2 py-0.5 text-xs text-white"
                  title={reward.description}
                >
                  {reward.icon || '🎁'} {reward.name}
                </span>
              ))}
              {event.rewards.length > 3 && (
                <span className="text-white/70 text-xs">+{event.rewards.length - 3} more</span>
              )}
            </div>
          )}
        </div>

        {/* CTA */}
        <Link
          to="/services"
          className="bg-white/20 backdrop-blur-sm hover:bg-white/30 text-white font-bold px-6 py-2 rounded-lg transition-colors border border-white/30"
        >
          Shop Event
        </Link>
      </div>
    </div>
  )
}

export default SeasonalEventBanner
