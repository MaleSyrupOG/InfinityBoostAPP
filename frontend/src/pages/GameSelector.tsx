import { ChevronRight } from 'lucide-react'
import InfinityLoader from '../components/InfinityLoader'
import { DISCORD_INVITE_URL } from '../constants'
import type { Game } from '../services/api'

const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000'

function resolveImageUrl(url: string | null) {
  if (!url) return null
  if (url.startsWith('http')) return url
  return `${API_URL}${url}`
}

interface GameSelectorProps {
  games: Game[]
  gamesLoading: boolean
  onGameSelect: (gameId: string) => void
}

export default function GameSelector({ games, gamesLoading, onGameSelect }: GameSelectorProps) {
  return (
    <div className="py-8 sm:py-12">
      <div className="container mx-auto px-4">
        <div className="text-center mb-8 sm:mb-12">
          <h1 className="text-2xl sm:text-4xl font-bold mb-3 sm:mb-4">Select Your Game</h1>
          <p className="text-sm sm:text-base text-gray-400 max-w-2xl mx-auto">
            Choose your game to browse our boosting services
          </p>
        </div>

        {gamesLoading ? (
          <div className="flex justify-center py-12">
            <InfinityLoader size="lg" color="gold" />
          </div>
        ) : games.length === 0 ? (
          <div className="text-center py-12 text-gray-400">
            No games available at the moment. Check back soon!
          </div>
        ) : (
          <div className={`grid grid-cols-1 ${games.length > 1 ? 'md:grid-cols-2' : ''} gap-6 max-w-3xl mx-auto justify-center`}>
            {games.map((game, index) => (
              <div
                key={game.id}
                onClick={() => {
                  if (game.is_active) onGameSelect(game.id)
                }}
                className={`group relative rounded-xl h-64 sm:h-80 overflow-hidden transition-all duration-300 bg-black ${
                  game.is_active
                    ? 'cursor-pointer hover:scale-105 hover:shadow-2xl hover:shadow-wow-gold/20 hover:ring-2 hover:ring-wow-gold'
                    : 'cursor-not-allowed'
                }`}
              >
                {/* Background image */}
                <div
                  className={`absolute inset-0 ${!game.is_active ? 'grayscale' : ''}`}
                  style={{
                    backgroundImage: `url("${resolveImageUrl(game.image_url) || ''}")`,
                    backgroundSize: 'cover',
                    backgroundPosition: 'center',
                  }}
                />

                {/* Dark gradient overlay */}
                <div
                  className="absolute inset-0"
                  style={{
                    background: game.is_active
                      ? 'linear-gradient(to top, rgba(0,0,0,0.85) 0%, rgba(0,0,0,0.3) 50%, transparent 100%)'
                      : 'linear-gradient(to top, rgba(0,0,0,0.9) 0%, rgba(0,0,0,0.5) 50%, rgba(0,0,0,0.3) 100%)'
                  }}
                />

                {/* POPULAR badge on first game */}
                {index === 0 && game.is_active && (
                  <div className="absolute top-3 right-3 z-20 bg-wow-gold text-black text-xs font-bold px-2.5 py-1 rounded-full shadow-lg">
                    POPULAR
                  </div>
                )}

                {/* Coming Soon overlay for disabled games */}
                {!game.is_active && (
                  <div className="absolute inset-0 z-10 flex items-center justify-center">
                    <div className="bg-black/60 backdrop-blur-sm border border-white/10 rounded-lg px-4 py-2">
                      <span className="text-white/70 font-semibold text-sm">Coming Soon</span>
                    </div>
                  </div>
                )}

                {/* Content */}
                <div className="relative z-10 h-full flex flex-col justify-end p-6">
                  <h2 className="text-xl sm:text-2xl font-bold text-white mb-1">
                    {game.name}
                  </h2>
                  {game.subtitle && (
                    <p className="text-wow-gold text-lg sm:text-xl font-semibold">
                      {game.subtitle}
                    </p>
                  )}

                  {game.is_active && (
                    <div className="mt-4">
                      <span className="inline-flex items-center gap-2 bg-black/60 backdrop-blur-md border border-wow-gold/40 text-wow-gold text-sm sm:text-base px-5 py-2.5 rounded-lg font-bold group-hover:bg-wow-gold group-hover:text-black transition-all duration-300 shadow-[0_0_15px_rgba(255,209,0,0.2)] w-fit">
                        Browse Services
                        <ChevronRight className="w-4 h-4 transition-transform group-hover:translate-x-1" />
                      </span>
                    </div>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}

        {/* More games coming soon */}
        <div className="text-center mt-8">
          <p className="text-midnight-silver/50 text-sm">
            More games coming soon. Stay tuned on our{' '}
            <a
              href={DISCORD_INVITE_URL}
              target="_blank"
              rel="noopener noreferrer"
              className="text-midnight-ethereal hover:text-wow-gold transition-colors"
            >
              Discord
            </a>{' '}
            for announcements.
          </p>
        </div>
      </div>
    </div>
  )
}
