import { useState, useRef, useEffect } from 'react'
import { HelpCircle } from 'lucide-react'

interface HelpTooltipProps {
  content: string
  position?: 'top' | 'bottom' | 'left' | 'right'
  size?: number
}

export default function HelpTooltip({ content, position = 'top', size = 14 }: HelpTooltipProps) {
  const [visible, setVisible] = useState(false)
  const ref = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!visible) return
    const handleClick = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) {
        setVisible(false)
      }
    }
    document.addEventListener('mousedown', handleClick)
    return () => document.removeEventListener('mousedown', handleClick)
  }, [visible])

  const positionClasses: Record<string, string> = {
    top: 'bottom-full left-1/2 -translate-x-1/2 mb-2',
    bottom: 'top-full left-1/2 -translate-x-1/2 mt-2',
    left: 'right-full top-1/2 -translate-y-1/2 mr-2',
    right: 'left-full top-1/2 -translate-y-1/2 ml-2',
  }

  return (
    <div ref={ref} className="relative inline-flex items-center">
      <button
        type="button"
        className="text-gray-500 hover:text-gray-300 transition-colors p-0.5"
        onMouseEnter={() => setVisible(true)}
        onMouseLeave={() => setVisible(false)}
        onClick={() => setVisible((v) => !v)}
        aria-label="Help"
      >
        <HelpCircle size={size} />
      </button>
      {visible && (
        <div
          className={`absolute z-50 w-56 px-3 py-2 text-xs text-gray-200 bg-wow-card border border-wow-gold/20 rounded-lg shadow-xl ${positionClasses[position]}`}
        >
          {content}
        </div>
      )}
    </div>
  )
}
