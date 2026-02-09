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

export default function InfinityLoader({
  size = 'md',
  color = 'gold',
  className = '',
}: InfinityLoaderProps) {
  const { width, height, strokeWidth } = sizeMap[size]
  const { stroke, glow } = colorMap[color]

  // SVG lemniscate (figure-8 / infinity) path centered in viewBox
  // The path traces a smooth infinity symbol
  const cx = 50
  const cy = 25
  const rx = 18
  const ry = 10

  const path = [
    `M ${cx} ${cy}`,
    `C ${cx + rx * 0.5} ${cy - ry * 1.5}, ${cx + rx * 1.5} ${cy - ry * 1.5}, ${cx + rx} ${cy}`,
    `C ${cx + rx * 0.5} ${cy + ry * 1.5}, ${cx - rx * 0.5} ${cy + ry * 1.5}, ${cx - rx} ${cy}`,
    `C ${cx - rx * 1.5} ${cy - ry * 1.5}, ${cx - rx * 0.5} ${cy - ry * 1.5}, ${cx} ${cy}`,
  ].join(' ')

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
        d={path}
        stroke={glow}
        strokeWidth={strokeWidth + 4}
        strokeLinecap="round"
        fill="none"
        className="infinity-glow-path"
      />
      {/* Main animated stroke */}
      <path
        d={path}
        stroke={stroke}
        strokeWidth={strokeWidth}
        strokeLinecap="round"
        fill="none"
        className="infinity-draw-path"
        style={{
          filter: `drop-shadow(0 0 6px ${glow})`,
        }}
      />
    </svg>
  )
}
