import { useState, useRef, useEffect } from 'react'
import { createPortal } from 'react-dom'
import { HelpCircle } from 'lucide-react'

interface HelpTooltipProps {
  content: string
  position?: 'top' | 'bottom' | 'left' | 'right'
  size?: number
}

export default function HelpTooltip({ content, position = 'top', size = 14 }: HelpTooltipProps) {
  const [visible, setVisible] = useState(false)
  const triggerRef = useRef<HTMLButtonElement>(null)
  const tooltipRef = useRef<HTMLDivElement>(null)
  const [coords, setCoords] = useState({ top: 0, left: 0 })

  useEffect(() => {
    if (!visible || !triggerRef.current) return

    const rect = triggerRef.current.getBoundingClientRect()
    const gap = 8

    switch (position) {
      case 'right':
        setCoords({ top: rect.top + rect.height / 2, left: rect.right + gap })
        break
      case 'left':
        setCoords({ top: rect.top + rect.height / 2, left: rect.left - gap })
        break
      case 'bottom':
        setCoords({ top: rect.bottom + gap, left: rect.left + rect.width / 2 })
        break
      default:
        setCoords({ top: rect.top - gap, left: rect.left + rect.width / 2 })
    }
  }, [visible, position])

  useEffect(() => {
    if (!visible) return
    const handleClick = (e: MouseEvent) => {
      if (
        triggerRef.current?.contains(e.target as Node) ||
        tooltipRef.current?.contains(e.target as Node)
      ) return
      setVisible(false)
    }
    document.addEventListener('mousedown', handleClick)
    return () => document.removeEventListener('mousedown', handleClick)
  }, [visible])

  const transformMap: Record<string, string> = {
    top: 'translate(-50%, -100%)',
    bottom: 'translate(-50%, 0)',
    left: 'translate(-100%, -50%)',
    right: 'translate(0, -50%)',
  }

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        className="inline-flex items-center text-gray-500 hover:text-gray-300 transition-colors p-0.5"
        onMouseEnter={() => setVisible(true)}
        onMouseLeave={() => setVisible(false)}
        onClick={() => setVisible((v) => !v)}
        aria-label="Help"
      >
        <HelpCircle size={size} />
      </button>
      {visible &&
        createPortal(
          // Over the menu of a phone, which has its own help and is over the pop-ups (PanelSidebar)
          <div
            ref={tooltipRef}
            className="fixed z-[1000000001] w-56 px-3 py-2 text-xs text-gray-200 bg-wow-card border border-wow-gold/20 rounded-lg shadow-xl pointer-events-auto"
            style={{
              top: coords.top,
              left: coords.left,
              transform: transformMap[position],
            }}
            onMouseEnter={() => setVisible(true)}
            onMouseLeave={() => setVisible(false)}
          >
            {content}
          </div>,
          document.body,
        )}
    </>
  )
}
