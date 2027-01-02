import type { ReactNode } from 'react'

interface InfinityLoaderProps {
  size?: 'sm' | 'md' | 'lg' | 'xl'
  color?: 'gold' | 'purple' | 'silver'
  className?: string
}

const sizeMap = {
  sm: { width: 24, height: 12, strokeWidth: 2 },
  md: { width: 48, height: 24, strokeWidth: 2.5 },
  lg: { width: 72, height: 36, strokeWidth: 3 },
  xl: { width: 120, height: 60, strokeWidth: 3.5 },
}

const colorMap = {
  gold: { stroke: '#FFD100', glow: 'rgba(255, 209, 0, 0.4)' },
  purple: { stroke: '#a855f7', glow: 'rgba(168, 85, 247, 0.4)' },
  silver: { stroke: '#a5b4fc', glow: 'rgba(165, 180, 252, 0.4)' },
}

/** The infinity of the brand, in a box of 100 by 50: two sides that are the same and cross in the middle. */
export const INFINITY = 'M 50 25 C 58 13, 80 7, 80 25 C 80 43, 58 37, 50 25 C 42 13, 20 7, 20 25 C 20 43, 42 37, 50 25 Z'

export default function InfinityLoader({
  size = 'md',
  color = 'gold',
  className = '',
}: InfinityLoaderProps) {
  const { width, height, strokeWidth } = sizeMap[size]
  const { stroke, glow } = colorMap[color]

  return (
    <svg
      width={width}
      height={height}
      viewBox="0 0 100 50"
      fill="none"
      className={`infinity-loader ${className}`}
      aria-label="Loading"
      role="img"
    >
      {/* Glow layer */}
      <path
        d={INFINITY}
        stroke={glow}
        strokeWidth={strokeWidth + 4}
        strokeLinecap="round"
        fill="none"
        className="infinity-glow-path"
      />
      {/* Main animated stroke */}
      <path
        d={INFINITY}
        stroke={stroke}
        strokeWidth={strokeWidth}
        strokeLinecap="round"
        fill="none"
        className="infinity-draw-path"
        pathLength={150}
        style={{
          filter: `drop-shadow(0 0 6px ${glow})`,
        }}
      />
    </svg>
  )
}

/** A page, or a list that is most of one, while it waits: the sign with what is on its way under it. */
export const Loading = ({ children }: { children: ReactNode }) => (
  <div className="flex flex-col items-center gap-4 py-8 text-center">
    <InfinityLoader size="lg" color="gold" />
    <p className="text-gray-400">{children}</p>
  </div>
)
