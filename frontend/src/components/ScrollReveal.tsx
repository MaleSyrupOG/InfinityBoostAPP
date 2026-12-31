import { motion, useReducedMotion, Variants } from 'framer-motion'
import { ReactNode } from 'react'

interface ScrollRevealProps {
  children: ReactNode
  delay?: number
  direction?: 'up' | 'left' | 'right' | 'fade'
  threshold?: number
  className?: string
}

export default function ScrollReveal({
  children,
  delay = 0,
  direction = 'up',
  threshold = 0.15,
  className = '',
}: ScrollRevealProps) {
  // For who asks for less movement it is there from the start: until they went down, the page was empty
  const isStill = useReducedMotion()
  const directionVariants: Variants = {
    hidden: {
      opacity: 0,
      y: direction === 'up' ? 30 : 0,
      x: direction === 'left' ? -30 : direction === 'right' ? 30 : 0,
    },
    visible: {
      opacity: 1,
      y: 0,
      x: 0,
      transition: {
        duration: 0.6,
        ease: 'easeOut',
        delay: delay / 1000, // framer-motion delay is in seconds
      },
    },
  }

  if (isStill) return <div className={className}>{children}</div>
  return (
    <motion.div
      variants={directionVariants}
      initial="hidden"
      whileInView="visible"
      viewport={{ once: true, amount: threshold }}
      className={className}
    >
      {children}
    </motion.div>
  )
}
