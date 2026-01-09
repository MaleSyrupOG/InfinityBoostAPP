import { Link } from 'react-router-dom'
import FlashSaleBanner from '../components/FlashSaleBanner'
import SeasonalEventBanner from '../components/SeasonalEventBanner'
import HiringBanner from '../components/HiringBanner'

function Home() {
  const features = [
    {
      icon: '🔑',
      title: 'Mythic+ Dungeons',
      description: 'Get your weekly keys done with our professional boosters.',
    },
    {
      icon: '⚔️',
      title: 'Raid Boosts',
      description: 'Clear raids on any difficulty with guaranteed loot.',
    },
    {
      icon: '🏆',
      title: 'PvP Services',
      description: 'Achieve any rating from 1800 to Gladiator.',
    },
  ]

  const stats = [
    { value: '10K+', label: 'Orders Completed' },
    { value: '500+', label: 'Active Boosters' },
    { value: '4.9', label: 'Average Rating' },
    { value: '24/7', label: 'Support' },
  ]

  return (
    <div>
      {/* Hero Section */}
      <section className="relative py-16 sm:py-24 md:py-32 overflow-hidden midnight-hero">
        {/* Animated void particles overlay */}
        <div className="absolute inset-0 void-particles opacity-60" />

        {/* Ethereal glow orbs */}
        <div className="absolute top-1/4 left-1/4 w-64 h-64 bg-midnight-purple/20 rounded-full blur-3xl void-pulse" />
        <div className="absolute bottom-1/4 right-1/4 w-48 h-48 bg-midnight-blue/30 rounded-full blur-3xl void-pulse" style={{ animationDelay: '2s' }} />

        <div className="container mx-auto px-4 relative z-10">
          <div className="max-w-3xl mx-auto text-center">
            {/* Midnight badge */}
            <div className="inline-flex items-center gap-2 bg-midnight-purple/20 border border-midnight-ethereal/30 rounded-full px-4 py-1.5 mb-6">
              <span className="w-2 h-2 bg-midnight-ethereal rounded-full animate-pulse" />
              <span className="text-midnight-silver text-sm">Ready for Midnight Expansion</span>
            </div>

            <h1 className="text-4xl sm:text-5xl md:text-6xl font-bold mb-6">
              <span className="text-wow-gold">Infinity</span>{' '}
              <span className="bg-gradient-to-r from-midnight-ethereal to-midnight-silver bg-clip-text text-transparent">Boost</span>
            </h1>

            <p className="text-base sm:text-lg md:text-xl text-midnight-silver/80 mb-8 max-w-2xl mx-auto">
              Prepare for the shadows of Quel'Thalas. Get the gear, achievements, and ratings
              you deserve before Midnight arrives. Pay with in-game gold.
            </p>

            <div className="flex flex-col sm:flex-row justify-center gap-3 sm:gap-4">
              <Link to="/services" className="btn-primary text-base sm:text-lg px-6 sm:px-8 py-3 shadow-lg shadow-wow-gold/20">
                Browse Services
              </Link>
              <a
                href="https://discord.gg/sNNhdhGRXB"
                target="_blank"
                rel="noopener noreferrer"
                className="btn-secondary text-base sm:text-lg px-6 sm:px-8 py-3 shadow-lg shadow-midnight-purple/20 inline-flex items-center justify-center gap-2"
              >
                <svg className="w-5 h-5" fill="currentColor" viewBox="0 0 24 24">
                  <path d="M20.317 4.37a19.791 19.791 0 0 0-4.885-1.515.074.074 0 0 0-.079.037c-.21.375-.444.864-.608 1.25a18.27 18.27 0 0 0-5.487 0 12.64 12.64 0 0 0-.617-1.25.077.077 0 0 0-.079-.037A19.736 19.736 0 0 0 3.677 4.37a.07.07 0 0 0-.032.027C.533 9.046-.32 13.58.099 18.057a.082.082 0 0 0 .031.057 19.9 19.9 0 0 0 5.993 3.03.078.078 0 0 0 .084-.028 14.09 14.09 0 0 0 1.226-1.994.076.076 0 0 0-.041-.106 13.107 13.107 0 0 1-1.872-.892.077.077 0 0 1-.008-.128 10.2 10.2 0 0 0 .372-.292.074.074 0 0 1 .077-.01c3.928 1.793 8.18 1.793 12.062 0a.074.074 0 0 1 .078.01c.12.098.246.198.373.292a.077.077 0 0 1-.006.127 12.299 12.299 0 0 1-1.873.892.077.077 0 0 0-.041.107c.36.698.772 1.362 1.225 1.993a.076.076 0 0 0 .084.028 19.839 19.839 0 0 0 6.002-3.03.077.077 0 0 0 .032-.054c.5-5.177-.838-9.674-3.549-13.66a.061.061 0 0 0-.031-.03zM8.02 15.33c-1.183 0-2.157-1.085-2.157-2.419 0-1.333.956-2.419 2.157-2.419 1.21 0 2.176 1.096 2.157 2.42 0 1.333-.956 2.418-2.157 2.418zm7.975 0c-1.183 0-2.157-1.085-2.157-2.419 0-1.333.955-2.419 2.157-2.419 1.21 0 2.176 1.096 2.157 2.42 0 1.333-.946 2.418-2.157 2.418z"/>
                </svg>
                Join Discord
              </a>
            </div>
          </div>
        </div>

        {/* Bottom gradient fade */}
        <div className="absolute bottom-0 left-0 right-0 h-24 bg-gradient-to-t from-wow-bg to-transparent" />
      </section>

      {/* Promotional Banners */}
      <section className="container mx-auto px-4 -mt-8 relative z-20">
        <SeasonalEventBanner />
        <FlashSaleBanner />
        <HiringBanner />
      </section>

      {/* Stats Section */}
      <section className="py-8 sm:py-12 bg-wow-card relative overflow-hidden">
        <div className="absolute inset-0 bg-gradient-to-r from-midnight-void/50 via-transparent to-midnight-void/50" />
        <div className="container mx-auto px-4 relative">
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4 sm:gap-8">
            {stats.map((stat) => (
              <div key={stat.label} className="text-center">
                <div className="text-2xl sm:text-3xl md:text-4xl font-bold text-wow-gold mb-1 sm:mb-2">{stat.value}</div>
                <div className="text-sm sm:text-base text-midnight-silver/70">{stat.label}</div>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Divider */}
      <div className="midnight-divider" />

      {/* Features Section */}
      <section className="py-12 sm:py-20 relative">
        <div className="container mx-auto px-4">
          <h2 className="text-2xl sm:text-3xl font-bold text-center mb-3">Our Services</h2>
          <p className="text-midnight-silver/60 text-center mb-8 sm:mb-12 max-w-xl mx-auto">
            Professional boosting services to prepare you for the coming darkness
          </p>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 sm:gap-6">
            {features.map((feature) => (
              <div
                key={feature.title}
                className="card ethereal-glow hover:border-midnight-ethereal/50 border border-midnight-purple/20 transition-all duration-300 p-4 sm:p-6 hover:-translate-y-1"
              >
                <div className="text-2xl sm:text-4xl mb-2 sm:mb-4">{feature.icon}</div>
                <h3 className="text-base sm:text-xl font-bold mb-1 sm:mb-2 text-white">{feature.title}</h3>
                <p className="text-sm sm:text-base text-midnight-silver/70">{feature.description}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* How It Works */}
      <section className="py-12 sm:py-20 bg-wow-card relative overflow-hidden">
        {/* Subtle background effect */}
        <div className="absolute inset-0 bg-gradient-to-b from-midnight-void/30 to-transparent" />

        <div className="container mx-auto px-4 relative">
          <h2 className="text-2xl sm:text-3xl font-bold text-center mb-8 sm:mb-12">How It Works</h2>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-6 sm:gap-8 max-w-4xl mx-auto">
            <div className="text-center">
              <div className="w-10 h-10 sm:w-12 sm:h-12 bg-gradient-to-br from-midnight-purple to-midnight-ethereal text-white rounded-full flex items-center justify-center text-lg sm:text-xl font-bold mx-auto mb-3 sm:mb-4 shadow-lg shadow-midnight-purple/30">
                1
              </div>
              <h3 className="text-base sm:text-lg font-bold mb-2">Choose Your Service</h3>
              <p className="text-sm sm:text-base text-midnight-silver/70">
                Browse our catalog and select the boost you need.
              </p>
            </div>
            <div className="text-center">
              <div className="w-10 h-10 sm:w-12 sm:h-12 bg-gradient-to-br from-midnight-purple to-midnight-ethereal text-white rounded-full flex items-center justify-center text-lg sm:text-xl font-bold mx-auto mb-3 sm:mb-4 shadow-lg shadow-midnight-purple/30">
                2
              </div>
              <h3 className="text-base sm:text-lg font-bold mb-2">Pay with Gold</h3>
              <p className="text-sm sm:text-base text-midnight-silver/70">
                Trade gold to our character in-game. Safe and simple.
              </p>
            </div>
            <div className="text-center">
              <div className="w-10 h-10 sm:w-12 sm:h-12 bg-gradient-to-br from-midnight-purple to-midnight-ethereal text-white rounded-full flex items-center justify-center text-lg sm:text-xl font-bold mx-auto mb-3 sm:mb-4 shadow-lg shadow-midnight-purple/30">
                3
              </div>
              <h3 className="text-base sm:text-lg font-bold mb-2">Get Boosted</h3>
              <p className="text-sm sm:text-base text-midnight-silver/70">
                Our pro players complete your order. Track progress in real-time.
              </p>
            </div>
          </div>
        </div>
      </section>

      {/* Divider */}
      <div className="midnight-divider" />

      {/* CTA Section */}
      <section className="py-12 sm:py-20 relative overflow-hidden">
        {/* Background glow */}
        <div className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 w-96 h-96 bg-midnight-purple/10 rounded-full blur-3xl" />

        <div className="container mx-auto px-4 text-center relative">
          <h2 className="text-2xl sm:text-3xl font-bold mb-4 sm:mb-6">
            Ready for <span className="text-midnight-ethereal">Midnight</span>?
          </h2>
          <p className="text-sm sm:text-base text-midnight-silver/70 mb-6 sm:mb-8 max-w-2xl mx-auto">
            Join thousands of satisfied customers. Login with Discord to place your first order
            or contact us on our Discord server for custom requests.
          </p>
          <Link to="/services" className="btn-primary text-base sm:text-lg px-6 sm:px-8 py-3 inline-block shadow-lg shadow-wow-gold/20">
            View All Services
          </Link>
        </div>
      </section>
    </div>
  )
}

export default Home
