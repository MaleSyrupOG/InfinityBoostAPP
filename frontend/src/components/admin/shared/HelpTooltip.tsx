import { useState, useRef, useEffect, useLayoutEffect } from 'react'
import { createPortal } from 'react-dom'
import { HelpCircle } from 'lucide-react'

interface HelpTooltipProps {
  content: string
  position?: 'top' | 'bottom' | 'left' | 'right'
  size?: number
}

/** What it leaves free around it. */
const GAP = 8

export default function HelpTooltip({ content, position = 'top', size = 14 }: HelpTooltipProps) {
  const [visible, setVisible] = useState(false)
  const isMouseOver = useRef(false)
  const triggerRef = useRef<HTMLButtonElement>(null)
  const tooltipRef = useRef<HTMLDivElement>(null)
  const [coords, setCoords] = useState({ top: 0, left: 0 })

  // Before it is seen: next to its button, and whole on the screen
  useLayoutEffect(() => {
    if (!visible || !triggerRef.current || !tooltipRef.current) return

    const rect = triggerRef.current.getBoundingClientRect()
    const { offsetWidth: width, offsetHeight: height } = tooltipRef.current
    const above = rect.top - GAP - height, below = rect.bottom + GAP
    let left = rect.left + (rect.width - width) / 2, top = position === 'bottom' || above < GAP ? below : above
    if (position === 'left' || position === 'right') {
      left = position === 'left' ? rect.left - GAP - width : rect.right + GAP
      top = rect.top + (rect.height - height) / 2
    }
    const inside = (place: number, size: number, room: number) => Math.max(GAP, Math.min(place, room - GAP - size))
    const { clientWidth, clientHeight } = document.documentElement
    setCoords({ left: inside(left, width, clientWidth), top: inside(top, height, clientHeight) })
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

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        className="relative inline-flex items-center text-gray-500 hover:text-gray-300 transition-colors p-0.5 max-md:before:absolute max-md:before:-inset-3.5"
        // A finger enters and presses at once, and the press would close what the entry opened: only a mouse opens it without one
        onPointerEnter={(event) => {
          isMouseOver.current = event.pointerType === 'mouse'
          if (isMouseOver.current) setVisible(true)
        }}
        onPointerLeave={() => {
          if (isMouseOver.current) setVisible(false)
          isMouseOver.current = false
        }}
        onClick={(event) => {
          // It can be inside a link, which is not what they press
          event.preventDefault()
          event.stopPropagation()
          setVisible((v) => isMouseOver.current || !v)
        }}
        aria-label="Help"
        aria-expanded={visible}
      >
        <HelpCircle size={size} />
      </button>
      {visible &&
        createPortal(
          // Over the menu of a phone, which has its own help and is over the pop-ups (PanelSidebar)
          <div
            ref={tooltipRef}
            className="fixed z-[1000000001] w-56 px-3 py-2 text-xs text-gray-200 bg-wow-card border border-wow-gold/20 rounded-lg shadow-xl pointer-events-auto"
            style={coords}
            onMouseEnter={() => setVisible(true)}
            onMouseLeave={() => setVisible(false)}
            // For React it is still inside the link of its button
            onClick={(event) => {
              event.stopPropagation()
              setVisible(false)
            }}
          >
            {content}
          </div>,
          document.body,
        )}
    </>
  )
}
