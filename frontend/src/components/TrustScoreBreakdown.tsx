import { useState, useRef, useEffect } from 'react'
import type { TrustBreakdown } from '../services/api/customer'
import { formatPercent } from '../utils/format'

interface TrustScoreBreakdownProps {
  score: number
  breakdown: TrustBreakdown | null
}

function scoreColor(score: number): string {
  if (score >= 80) return 'bg-green-500'
  if (score >= 60) return 'bg-yellow-500'
  if (score >= 40) return 'bg-orange-500'
  return 'bg-red-500'
}

function scoreBadgeColor(score: number): string {
  if (score >= 80) return 'bg-green-500/20 text-green-400'
  if (score >= 60) return 'bg-yellow-500/20 text-yellow-400'
  if (score >= 40) return 'bg-orange-500/20 text-orange-400'
  return 'bg-red-500/20 text-red-400'
}

export default function TrustScoreBreakdown({ score, breakdown }: TrustScoreBreakdownProps) {
  const [isOpen, setIsOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)

  useEffect(() => {
    function handleClickOutside(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) {
        setIsOpen(false)
      }
    }
    if (isOpen) {
      document.addEventListener('mousedown', handleClickOutside)
      return () => document.removeEventListener('mousedown', handleClickOutside)
    }
  }, [isOpen])

  const factors = breakdown
    ? [
        breakdown.completions,
        breakdown.rating,
        breakdown.response_time,
        breakdown.acceptance_rate,
        breakdown.account_age,
      ]
    : []

  return (
    <div className="relative inline-block" ref={ref}>
      <button
        onClick={() => setIsOpen(!isOpen)}
        onMouseEnter={() => setIsOpen(true)}
        onMouseLeave={() => setIsOpen(false)}
        className={`text-lg font-bold px-3 py-1 rounded-full cursor-pointer transition-colors hover:ring-2 hover:ring-white/20 ${scoreBadgeColor(score)}`}
        title="Click for breakdown"
      >
        {score}
      </button>

      {isOpen && breakdown && (
        <div className="absolute right-0 top-full mt-2 w-64 bg-wow-card border border-gray-700 rounded-lg shadow-xl p-4 z-50">
          <div className="text-sm font-semibold mb-3 text-gray-300">Trust Score Breakdown</div>
          <div className="space-y-2.5">
            {factors.map((factor) => (
              <div key={factor.label}>
                <div className="flex justify-between text-xs mb-1">
                  <span className="text-gray-400">{factor.label}</span>
                  <span className="text-white font-mono">{factor.score}/100 <span className="text-gray-500">({formatPercent(factor.weight)})</span></span>
                </div>
                <div className="w-full bg-gray-700 rounded-full h-1.5">
                  <div
                    className={`h-1.5 rounded-full transition-all ${scoreColor(factor.score)}`}
                    style={{ width: `${factor.score}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
          <div className="mt-3 pt-2 border-t border-gray-700 flex justify-between text-xs">
            <span className="text-gray-400">Overall</span>
            <span className={`font-bold ${score >= 80 ? 'text-green-400' : score >= 60 ? 'text-yellow-400' : score >= 40 ? 'text-orange-400' : 'text-red-400'}`}>
              {score}/100
            </span>
          </div>
        </div>
      )}
    </div>
  )
}
