interface EmptyStateProps {
  variant: 'rolling' | 'orders' | 'earnings' | 'generic'
  title: string
  description?: string
  action?: {
    label: string
    onClick?: () => void
    href?: string
  }
}

function RollingIcon() {
  return (
    <svg width="80" height="80" viewBox="0 0 80 80" fill="none" xmlns="http://www.w3.org/2000/svg">
      {/* Dice body */}
      <rect x="16" y="16" width="48" height="48" rx="8" stroke="rgba(168, 85, 247, 0.5)" strokeWidth="2" fill="rgba(168, 85, 247, 0.08)" />
      {/* Dots */}
      <circle cx="30" cy="30" r="3" fill="rgba(168, 85, 247, 0.6)" />
      <circle cx="50" cy="30" r="3" fill="rgba(168, 85, 247, 0.6)" />
      <circle cx="40" cy="40" r="3" fill="rgba(168, 85, 247, 0.6)" />
      <circle cx="30" cy="50" r="3" fill="rgba(168, 85, 247, 0.6)" />
      <circle cx="50" cy="50" r="3" fill="rgba(168, 85, 247, 0.6)" />
      {/* Motion lines */}
      <path d="M10 24L4 20" stroke="rgba(168, 85, 247, 0.3)" strokeWidth="1.5" strokeLinecap="round" />
      <path d="M10 40L3 40" stroke="rgba(168, 85, 247, 0.3)" strokeWidth="1.5" strokeLinecap="round" />
      <path d="M10 56L4 60" stroke="rgba(168, 85, 247, 0.3)" strokeWidth="1.5" strokeLinecap="round" />
    </svg>
  )
}

function OrdersIcon() {
  return (
    <svg width="80" height="80" viewBox="0 0 80 80" fill="none" xmlns="http://www.w3.org/2000/svg">
      {/* Scroll body */}
      <rect x="20" y="12" width="40" height="56" rx="4" stroke="rgba(255, 209, 0, 0.5)" strokeWidth="2" fill="rgba(255, 209, 0, 0.05)" />
      {/* Scroll top curl */}
      <path d="M20 16C20 16 16 16 16 20C16 24 20 24 20 24" stroke="rgba(255, 209, 0, 0.4)" strokeWidth="2" fill="none" />
      <path d="M60 16C60 16 64 16 64 20C64 24 60 24 60 24" stroke="rgba(255, 209, 0, 0.4)" strokeWidth="2" fill="none" />
      {/* Lines */}
      <line x1="28" y1="28" x2="52" y2="28" stroke="rgba(255, 209, 0, 0.3)" strokeWidth="1.5" strokeLinecap="round" />
      <line x1="28" y1="36" x2="48" y2="36" stroke="rgba(255, 209, 0, 0.3)" strokeWidth="1.5" strokeLinecap="round" />
      <line x1="28" y1="44" x2="50" y2="44" stroke="rgba(255, 209, 0, 0.3)" strokeWidth="1.5" strokeLinecap="round" />
      <line x1="28" y1="52" x2="44" y2="52" stroke="rgba(255, 209, 0, 0.3)" strokeWidth="1.5" strokeLinecap="round" />
    </svg>
  )
}

function EarningsIcon() {
  return (
    <svg width="80" height="80" viewBox="0 0 80 80" fill="none" xmlns="http://www.w3.org/2000/svg">
      {/* Coin stack base */}
      <ellipse cx="40" cy="58" rx="20" ry="6" stroke="rgba(255, 209, 0, 0.5)" strokeWidth="2" fill="rgba(255, 209, 0, 0.05)" />
      <ellipse cx="40" cy="50" rx="20" ry="6" stroke="rgba(255, 209, 0, 0.5)" strokeWidth="2" fill="rgba(255, 209, 0, 0.08)" />
      <ellipse cx="40" cy="42" rx="20" ry="6" stroke="rgba(255, 209, 0, 0.5)" strokeWidth="2" fill="rgba(255, 209, 0, 0.1)" />
      {/* Top coin */}
      <ellipse cx="40" cy="34" rx="20" ry="6" stroke="rgba(255, 209, 0, 0.6)" strokeWidth="2" fill="rgba(255, 209, 0, 0.15)" />
      {/* G symbol on top coin */}
      <text x="40" y="38" textAnchor="middle" fill="rgba(255, 209, 0, 0.5)" fontSize="10" fontWeight="bold">G</text>
      {/* Sparkle */}
      <path d="M62 22L64 18L66 22L64 26Z" fill="rgba(255, 209, 0, 0.4)" />
      <path d="M18 28L20 24L22 28L20 32Z" fill="rgba(255, 209, 0, 0.3)" />
    </svg>
  )
}

function GenericIcon() {
  return (
    <svg width="80" height="80" viewBox="0 0 100 50" fill="none" xmlns="http://www.w3.org/2000/svg">
      <path
        d="M75 25C75 11.2 63.8 2 50 2C42.5 2 35.7 5.5 31.3 11.3C26.8 5.5 20 2 12.5 2C5.6 2 0 7.6 0 14.5C0 21.4 5.6 27 12.5 27C20 27 26.8 23.5 31.3 17.7C35.7 23.5 42.5 27 50 27C63.8 27 75 38.8 75 25Z"
        stroke="rgba(168, 85, 247, 0.4)"
        strokeWidth="2"
        fill="none"
        transform="translate(12.5, 12)"
      />
    </svg>
  )
}

const illustrations = {
  rolling: RollingIcon,
  orders: OrdersIcon,
  earnings: EarningsIcon,
  generic: GenericIcon,
}

export default function EmptyState({ variant, title, description, action }: EmptyStateProps) {
  const Illustration = illustrations[variant]

  return (
    <div className="text-center py-10 border-2 border-dashed border-midnight-purple/30 rounded-xl bg-midnight-void/20 hover:bg-midnight-void/40 transition-colors duration-300 mx-auto w-full max-w-lg">
      <div className="flex justify-center mb-4 opacity-80 drop-shadow-[0_0_15px_rgba(168,85,247,0.4)]">
        <Illustration />
      </div>
      <h3 className="text-lg font-bold text-white mb-2">{title}</h3>
      {description && (
        <p className="text-sm text-gray-400 max-w-xs mx-auto mb-4">{description}</p>
      )}
      {action && (
        action.href ? (
          <a href={action.href} className="btn-primary text-sm px-4 py-2 inline-block">
            {action.label}
          </a>
        ) : action.onClick ? (
          <button onClick={action.onClick} className="btn-primary text-sm px-4 py-2">
            {action.label}
          </button>
        ) : null
      )}
    </div>
  )
}
