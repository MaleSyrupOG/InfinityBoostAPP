import { useState, useEffect, useCallback, useRef, useMemo } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import { ChevronRight, ChevronLeft, X } from 'lucide-react'
import { useAuth } from '../../context/AuthContext'
import { adminApi } from '../../services/api'
import { hasRole, hasPermission } from '../../services/api/auth'

interface WalkthroughStep {
  target: string
  title: string
  description: string
  permission?: string
}

const ALL_STEPS: WalkthroughStep[] = [
  {
    target: '[data-walkthrough="command-center"]',
    title: 'Command Center',
    description: 'Your at-a-glance overview. Colored cards show items needing attention — click any card to open the list of what it counts.',
  },
  {
    target: '[data-walkthrough="sidebar"]',
    title: 'Navigation',
    description: 'All platform sections organized by category. Badge numbers show items needing your attention.',
  },
  {
    target: '[data-walkthrough="stats-bar"]',
    title: 'Key Metrics',
    description: 'In Command Center: how the platform goes, in all and in the last 7 days, and the orders in each status. The arrows compare those days with the 7 before.',
    permission: 'MANAGE_ORDERS',
  },
  {
    target: '[data-walkthrough="header-profile"]',
    title: 'Your Profile & Help',
    description: 'Read your notifications here. The menu next to them has your settings, and re-opens this guide anytime from the Help & Guide item.',
  },
]

interface PopoverPosition {
  top: number
  left: number
  arrowSide: 'top' | 'bottom' | 'left' | 'right'
}

/** Where a step points at now. A phone has some of them in another place, and the one of a computer is there too, hidden. */
function onScreen(target: string): DOMRect | undefined {
  return [...document.querySelectorAll(target)].map((el) => el.getBoundingClientRect()).find((rect) => (
    rect.width > 0 && rect.height > 0 && rect.right > 0 && rect.left < window.innerWidth
  ))
}

/** Without anything to point at, as the cards of the Command Center from another page, a step is said in the middle. */
function inTheMiddle(): PopoverPosition {
  return { top: window.innerHeight / 2 - 80, left: Math.max(16, window.innerWidth / 2 - 160), arrowSide: 'top' }
}

function computePosition(rect: DOMRect): PopoverPosition {
  const popoverW = 320
  const popoverH = 160
  const gap = 16

  // Prefer placing below the target
  if (rect.bottom + gap + popoverH < window.innerHeight) {
    return {
      top: rect.bottom + gap,
      left: Math.max(16, Math.min(rect.left + rect.width / 2 - popoverW / 2, window.innerWidth - popoverW - 16)),
      arrowSide: 'top',
    }
  }

  // Place above if no room below
  if (rect.top - gap - popoverH > 0) {
    return {
      top: rect.top - gap - popoverH,
      left: Math.max(16, Math.min(rect.left + rect.width / 2 - popoverW / 2, window.innerWidth - popoverW - 16)),
      arrowSide: 'bottom',
    }
  }

  // Place to the right
  if (rect.right + gap + popoverW < window.innerWidth) {
    return {
      top: Math.max(16, rect.top + rect.height / 2 - popoverH / 2),
      left: rect.right + gap,
      arrowSide: 'left',
    }
  }

  // Fallback: center of screen
  return {
    top: window.innerHeight / 2 - popoverH / 2,
    left: window.innerWidth / 2 - popoverW / 2,
    arrowSide: 'top',
  }
}

interface AdminWalkthroughProps {
  /** Incrementing trigger value — change to re-open the walkthrough */
  triggerCount?: number
  onComplete?: () => void
}

export default function AdminWalkthrough({ triggerCount = 0, onComplete }: AdminWalkthroughProps) {
  const { user, refreshUser } = useAuth()
  const [active, setActive] = useState(false)
  const [currentStep, setCurrentStep] = useState(0)
  const [position, setPosition] = useState<PopoverPosition | null>(null)
  const [targetRect, setTargetRect] = useState<DOMRect | null>(null)
  const dismissedRef = useRef(false)
  const dismissingRef = useRef(false)
  const lastTriggerRef = useRef(0)

  // Patch #3: memoize steps to avoid new array reference every render
  const permissionsKey = (user?.admin_permissions || []).join(',')
  const steps = useMemo(
    () => ALL_STEPS.filter((step) => !step.permission || hasPermission(user, step.permission)),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [permissionsKey, user?.is_owner]
  )

  // Patch #4: clamp currentStep when steps array shrinks
  const safeStep = steps.length > 0 ? Math.min(currentStep, steps.length - 1) : 0

  // Patch #7: reset dismissedRef when has_seen_walkthrough changes to false
  useEffect(() => {
    if (user?.has_seen_walkthrough === false) {
      dismissedRef.current = false
    }
  }, [user?.has_seen_walkthrough])

  const isAdmin = hasRole(user, 'admin')
  // Patch #8: force-trigger via incrementing counter instead of boolean
  useEffect(() => {
    if (triggerCount > 0 && triggerCount !== lastTriggerRef.current) {
      lastTriggerRef.current = triggerCount
      dismissedRef.current = false
      dismissingRef.current = false
      setActive(true)
      setCurrentStep(0)
      return
    }
    // Patch #10: narrow dependency to specific user fields
    if (isAdmin && user?.has_seen_walkthrough !== true && !dismissedRef.current) {
      // Small delay to let dashboard render first
      const timer = setTimeout(() => setActive(true), 800)
      return () => clearTimeout(timer)
    }
  }, [user?.has_seen_walkthrough, isAdmin, triggerCount])

  const updatePosition = useCallback(() => {
    if (!active || steps.length === 0) return
    const rect = onScreen(steps[safeStep].target)
    setTargetRect(rect ?? null)
    setPosition(rect ? computePosition(rect) : inTheMiddle())
  }, [active, safeStep, steps])

  // Command Center can be longer than the screen, and what is not on it cannot be pointed at
  useEffect(() => {
    if (!active || steps.length === 0) return
    document.querySelector(`main ${steps[safeStep].target}`)?.scrollIntoView({ block: 'nearest' })
  }, [active, safeStep, steps])

  // Patch #6: only register listeners when walkthrough is active
  useEffect(() => {
    if (!active) return
    updatePosition()
    window.addEventListener('resize', updatePosition)
    window.addEventListener('scroll', updatePosition, true)
    return () => {
      window.removeEventListener('resize', updatePosition)
      window.removeEventListener('scroll', updatePosition, true)
    }
  }, [updatePosition, active])

  const dismiss = useCallback(async () => {
    if (dismissingRef.current) return
    dismissingRef.current = true
    setActive(false)
    dismissedRef.current = true
    onComplete?.()
    try {
      await adminApi.markWalkthroughSeen()
      await refreshUser()
    } catch {
      // Non-critical — walkthrough dismissal is best-effort
    } finally {
      dismissingRef.current = false
    }
  }, [onComplete, refreshUser])

  const handleNext = () => {
    if (safeStep < steps.length - 1) {
      setCurrentStep(safeStep + 1)
    } else {
      dismiss()
    }
  }

  const handlePrev = () => {
    if (safeStep > 0) {
      setCurrentStep(safeStep - 1)
    }
  }

  if (!active || steps.length === 0) return null

  // Spotlight clip-path: cut a rectangle out of the overlay
  const padding = 8
  const clipPath = targetRect
    ? `polygon(
        0% 0%, 0% 100%, 100% 100%, 100% 0%, 0% 0%,
        ${targetRect.left - padding}px ${targetRect.top - padding}px,
        ${targetRect.left - padding}px ${targetRect.bottom + padding}px,
        ${targetRect.right + padding}px ${targetRect.bottom + padding}px,
        ${targetRect.right + padding}px ${targetRect.top - padding}px,
        ${targetRect.left - padding}px ${targetRect.top - padding}px
      )`
    : undefined

  const step = steps[safeStep]

  return (
    <AnimatePresence>
      {active && (
        <>
          {/* Dark overlay with spotlight cutout */}
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.3 }}
            className="fixed inset-0 z-[60] pointer-events-auto"
            style={{
              backgroundColor: 'rgba(0, 0, 0, 0.75)',
              clipPath,
            }}
            onClick={dismiss}
          />

          {/* Spotlight border ring */}
          {targetRect && (
            <motion.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              className="fixed z-[61] pointer-events-none rounded-lg"
              style={{
                top: targetRect.top - padding,
                left: targetRect.left - padding,
                width: targetRect.width + padding * 2,
                height: targetRect.height + padding * 2,
                boxShadow: '0 0 0 2px rgba(255, 215, 0, 0.5), 0 0 20px rgba(255, 215, 0, 0.15)',
              }}
            />
          )}

          {/* Popover */}
          {position && (
            <motion.div
              key={safeStep}
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -10 }}
              transition={{ duration: 0.25 }}
              className="fixed z-[62] w-80 max-w-[calc(100vw-2rem)] bg-wow-card border border-wow-gold/30 rounded-xl shadow-2xl p-5"
              style={{ top: position.top, left: position.left }}
            >
              {/* Close button */}
              <button
                onClick={dismiss}
                className="absolute top-3 right-3 text-gray-500 hover:text-white transition-colors"
                aria-label="Close walkthrough"
              >
                <X size={16} />
              </button>

              <h3 className="text-wow-gold font-bold text-sm mb-2">
                {step.title}
              </h3>
              <p className="text-gray-300 text-sm leading-relaxed mb-4">
                {step.description}
              </p>

              <div className="flex items-center justify-between">
                <span className="text-xs text-gray-500">
                  {safeStep + 1} of {steps.length}
                </span>
                <div className="flex items-center gap-2">
                  {safeStep > 0 && (
                    <button
                      onClick={handlePrev}
                      className="flex items-center gap-1 px-3 py-1.5 text-xs text-gray-400 hover:text-white rounded-lg hover:bg-wow-accent/50 transition-colors"
                    >
                      <ChevronLeft size={14} />
                      Back
                    </button>
                  )}
                  <button
                    onClick={handleNext}
                    className="flex items-center gap-1 px-3 py-1.5 text-xs bg-wow-gold/20 text-wow-gold hover:bg-wow-gold/30 rounded-lg transition-colors font-medium"
                  >
                    {safeStep < steps.length - 1 ? (
                      <>Next <ChevronRight size={14} /></>
                    ) : (
                      'Got it!'
                    )}
                  </button>
                </div>
              </div>
            </motion.div>
          )}
        </>
      )}
    </AnimatePresence>
  )
}
