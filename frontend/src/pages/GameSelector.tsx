import { ChevronRight } from 'lucide-react'
import { pictureUrl } from '../components/CatalogPicture'
import type { Game } from '../services/api'

interface GameSelectorProps {
  games: Game[]
  onGameSelect: (gameId: string) => void
}

export default function GameSelector({ games, onGameSelect }: GameSelectorProps) {
  return (
    <div className="py-8 sm:py-12">
      <div className="container mx-auto px-4">
        <div className="text-center mb-8 sm:mb-12">
          <h1 className="text-3xl sm:text-4xl font-bold mb-3">Choose Your Game</h1>
          <p className="text-gray-400 max-w-2xl mx-auto">Each game has its own services.</p>
        </div>

        {games.length === 0 ? (
          <div className="text-center py-12 text-gray-400">
            No games available at the moment. Check back soon!
          </div>
        ) : (
          <div className={`grid grid-cols-1 ${games.length > 1 ? 'md:grid-cols-2' : ''} gap-6 max-w-3xl mx-auto justify-center`}>
            {games.map((game) => (
              <button
                key={game.id}
                type="button"
                disabled={!game.is_active}
                onClick={() => onGameSelect(game.id)}
                className={`group relative text-left rounded-xl h-64 sm:h-80 overflow-hidden transition-all duration-300 bg-black ${
                  game.is_active
                    ? 'cursor-pointer hover:scale-105 hover:shadow-2xl hover:shadow-wow-gold/20 hover:ring-2 hover:ring-wow-gold'
                    : 'cursor-not-allowed'
                }`}
              >
                {/* Background image */}
                <div
                  className={`absolute inset-0 ${!game.is_active ? 'grayscale' : ''}`}
                  style={{
                    backgroundImage: game.image_url ? `url("${pictureUrl(game.image_url)}")` : undefined,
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
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
