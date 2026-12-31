import type { CSSProperties } from 'react'

export const CHART_COLORS = {
  gold: '#FFD100',
  goldMuted: 'rgba(255, 209, 0, 0.3)',
  goldSubtle: 'rgba(255, 209, 0, 0.1)',
  gridLine: 'rgba(30, 26, 58, 0.5)',
  axisText: '#9CA3AF',
  tooltipBg: '#0f0a1a',
  tooltipBorder: 'rgba(30, 26, 58, 0.5)',
  cardBg: '#12111f',
  barHover: 'rgba(255, 209, 0, 0.9)',
} as const

export const CHART_MARGINS = {
  top: 10,
  right: 10,
  bottom: 0,
  left: 0,
} as const

export const TOOLTIP_STYLE: CSSProperties = {
  backgroundColor: CHART_COLORS.tooltipBg,
  border: `1px solid ${CHART_COLORS.tooltipBorder}`,
  borderRadius: '8px',
  color: '#ffffff',
  fontSize: '12px',
  padding: '8px 12px',
} as const

export const ANIMATION_DURATION = 300 as const

export { TIER_COLORS } from '../../../utils/status'
