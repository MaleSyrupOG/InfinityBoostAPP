import { useState, useEffect, useRef, useCallback } from 'react'
import { Link } from 'react-router'
import { KeyRound, Swords, Trophy, TrendingUp, Search, Coins, Rocket } from 'lucide-react'
import { motion, useScroll, useTransform, useInView } from 'framer-motion'
import FlashSaleBanner from '../components/FlashSaleBanner'
import SeasonalEventBanner from '../components/SeasonalEventBanner'
import HiringBanner from '../components/HiringBanner'
import ScrollReveal from '../components/ScrollReveal'
import { SEO } from '../components/SEO'
import ReviewMarquee from '../components/ReviewMarquee'
import BoosterProfiles from '../components/BoosterProfiles'
import Reviews from '../components/Reviews'

function CountUpStat({ value, label }: { value: string; label: string }) {
  const [display, setDisplay] = useState(value)
  const ref = useRef<HTMLDivElement>(null)
  const isInView = useInView(ref, { once: true, amount: 0.3 })
  const hasAnimated = useRef(false)

  const animate = useCallback(() => {
    if (hasAnimated.current) return
    hasAnimated.current = true

    if (value === '24/7') {
      setDisplay('24/7')
      return
    }

    const kMatch = value.match(/^(\d+)K\+$/)
    if (kMatch) {
      const target = parseInt(kMatch[1], 10)
      animateNumber(0, target, 1500, (n) => setDisplay(`${n}K+`))
      return
    }

    const decimalMatch = value.match(/^(\d+\.\d+)$/)
    if (decimalMatch) {
      const target = parseFloat(decimalMatch[1])
      animateDecimal(0, target, 1500, (n) => setDisplay(n.toFixed(1)))
      return
    }

    const intSuffixMatch = value.match(/^(\d+)\+$/)
    if (intSuffixMatch) {
      const target = parseInt(intSuffixMatch[1], 10)
      animateNumber(0, target, 1500, (n) => setDisplay(`${n}+`))
      return
    }
  }, [value])

  useEffect(() => {
    if (isInView) {
      animate()
    }
  }, [isInView, animate])

  return (
    <div ref={ref} className="text-center">
      <div className="text-2xl sm:text-3xl md:text-4xl font-bold text-wow-gold mb-1 sm:mb-2">
        {display}
      </div>
      <div className="text-sm sm:text-base text-midnight-silver/70">{label}</div>
      {value !== '24/7' && (
        <TrendingUp className="w-4 h-4 text-green-400 mx-auto mt-1" />
      )}
    </div>
  )
}

function animateNumber(from: number, to: number, duration: number, onUpdate: (n: number) => void) {
  const start = performance.now()
  function step(now: number) {
    const elapsed = now - start
    const progress = Math.min(elapsed / duration, 1)
    const eased = 1 - Math.pow(1 - progress, 3)
    const current = Math.round(from + (to - from) * eased)
    onUpdate(current)
    if (progress < 1) requestAnimationFrame(step)
  }
  requestAnimationFrame(step)
}

function animateDecimal(from: number, to: number, duration: number, onUpdate: (n: number) => void) {
  const start = performance.now()
  function step(now: number) {
    const elapsed = now - start
    const progress = Math.min(elapsed / duration, 1)
    const eased = 1 - Math.pow(1 - progress, 3)
    const current = from + (to - from) * eased
    onUpdate(current)
    if (progress < 1) requestAnimationFrame(step)
  }
  requestAnimationFrame(step)
}

function Home() {
  const heroRef = useRef<HTMLDivElement>(null)
  const { scrollY } = useScroll()
  const parallaxY = useTransform(scrollY, [0, 1000], [0, 300])

  const features = [
    {
      icon: KeyRound,
      iconColor: 'text-yellow-400',
      gradientFrom: 'from-yellow-500/20',
      gradientTo: 'to-amber-600/20',
      title: 'Mythic+ Dungeons',
      description: 'Get your weekly keys done with our professional boosters.',
    },
    {
      icon: Swords,
      iconColor: 'text-red-400',
      gradientFrom: 'from-red-500/20',
      gradientTo: 'to-orange-600/20',
      title: 'Raid Boosts',
      description: 'Clear raids on any difficulty with guaranteed loot.',
    },
    {
      icon: Trophy,
      iconColor: 'text-emerald-400',
      gradientFrom: 'from-emerald-500/20',
      gradientTo: 'to-teal-600/20',
      title: 'PvP Services',
      description: 'Achieve any rating from 1800 to Gladiator.',
    },
  ]

  const stats = [
    { value: '12,450+', label: 'Orders Completed' },
    { value: '530+', label: 'Active Boosters' },
    { value: '4.89', label: 'Average Rating' },
    { value: '24/7', label: 'Support' },
  ]

  const howItWorks = [
    {
      icon: Search,
      title: 'Choose Your Service',
      description: 'Browse our catalog and select the boost you need.',
    },
    {
      icon: Coins,
      title: 'Pay with Gold',
      description: 'Trade gold to our character in-game. Safe and simple.',
    },
    {
      icon: Rocket,
      title: 'Get Boosted',
      description: 'Our pro players complete your order. Track progress in real-time.',
    },
  ]

  return (
    <div>
      <SEO
        title="WoW Boosting for Gold - Mythic+, Raids, PvP"
        description="Infinity Boost offers premium WoW boosting services for gold. Mythic+ dungeons, raid clears, PvP rating, leveling, and more."
        keywords="WoW boost, WoW boosting, Mythic+ boost, raid boost, PvP boost, WoW gold, World of Warcraft"
      />
      {/* Hero Section with Background Image */}
      <section ref={heroRef} className="relative py-20 sm:py-28 md:py-36 overflow-hidden">
        {/* Background image with parallax */}
        <motion.div
          className="absolute inset-0 bg-cover bg-center"
          style={{
            backgroundImage: 'url("/The-Singularity.jpeg")',
            y: parallaxY,
          }}
        />

        {/* Dark gradient overlay for text readability */}
        <div className="absolute inset-0 bg-gradient-to-b from-wow-bg/70 via-wow-bg/50 to-wow-bg" />

        {/* Animated void particles overlay */}
        <div className="absolute inset-0 void-particles opacity-40" />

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

            <h1 className="text-4xl sm:text-5xl md:text-6xl font-bold mb-6 leading-snug drop-shadow-[0_0_15px_rgba(255,215,0,0.3)]">
              <span className="text-shimmer inline-block pb-2 px-2">Infinity Boost</span>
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
      <ScrollReveal>
        <section className="py-8 sm:py-12 bg-wow-card relative overflow-hidden">
          <div className="absolute inset-0 bg-gradient-to-r from-midnight-void/50 via-transparent to-midnight-void/50" />
          <div className="container mx-auto px-4 relative">
            <div className="grid grid-cols-2 md:grid-cols-4 gap-4 sm:gap-8">
              {stats.map((stat) => (
                <CountUpStat key={stat.label} value={stat.value} label={stat.label} />
              ))}
            </div>
          </div>
        </section>
      </ScrollReveal>

      {/* Review Marquee */}
      <ReviewMarquee />

      {/* Divider */}
      <div className="midnight-divider" />

      {/* Features Section */}
      <section className="py-12 sm:py-20 relative">
        <div className="container mx-auto px-4">
          <ScrollReveal>
            <h2 className="text-2xl sm:text-3xl font-bold text-center mb-3">Our Services</h2>
            <p className="text-midnight-silver/60 text-center mb-8 sm:mb-12 max-w-xl mx-auto">
              Professional boosting services to prepare you for the coming darkness
            </p>
          </ScrollReveal>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 sm:gap-6">
            {features.map((feature, index) => {
              const Icon = feature.icon
              return (
                <ScrollReveal key={feature.title} delay={index * 100}>
                  <div className="card card-interactive ethereal-glow hover:border-midnight-ethereal/50 border border-midnight-purple/20 transition-all duration-300 p-4 sm:p-6">
                    <div className={`w-12 h-12 sm:w-14 sm:h-14 rounded-full bg-gradient-to-br ${feature.gradientFrom} ${feature.gradientTo} flex items-center justify-center mb-3 sm:mb-4`}>
                      <Icon className={`w-6 h-6 sm:w-7 sm:h-7 ${feature.iconColor}`} />
                    </div>
                    <h3 className="text-base sm:text-xl font-bold mb-1 sm:mb-2 text-white" style={{ fontFamily: 'inherit' }}>{feature.title}</h3>
                    <p className="text-sm sm:text-base text-midnight-silver/70">{feature.description}</p>
                  </div>
                </ScrollReveal>
              )
            })}
          </div>
        </div>
      </section>

      {/* Featured Boosters */}
      <ScrollReveal>
        <section className="py-12 sm:py-20 bg-wow-card relative overflow-hidden">
          <div className="absolute inset-0 bg-gradient-to-b from-midnight-void/30 to-transparent" />
          <div className="container mx-auto px-4 relative">
            <h2 className="text-2xl sm:text-3xl font-bold text-center mb-3">Our Boosters</h2>
            <p className="text-midnight-silver/60 text-center mb-8 sm:mb-12 max-w-xl mx-auto">
              Experienced players ready to help you achieve your goals
            </p>
            <BoosterProfiles />
          </div>
        </section>
      </ScrollReveal>

      {/* Divider */}
      <div className="midnight-divider" />

      {/* How It Works */}
      <ScrollReveal>
        <section className="py-12 sm:py-20 bg-wow-card relative overflow-hidden">
          <div className="absolute inset-0 bg-gradient-to-b from-midnight-void/30 to-transparent" />
          <div className="container mx-auto px-4 relative">
            <h2 className="text-2xl sm:text-3xl font-bold text-center mb-8 sm:mb-12">How It Works</h2>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-6 sm:gap-8 max-w-4xl mx-auto">
              {howItWorks.map((step, index) => {
                const Icon = step.icon
                return (
                  <ScrollReveal key={step.title} delay={index * 150}>
                    <div className="text-center relative">
                      {index < howItWorks.length - 1 && (
                        <div className="hidden sm:block absolute top-6 left-[calc(50%+2rem)] w-[calc(100%-4rem)] border-t-2 border-dashed border-midnight-purple/40" />
                      )}
                      <div className="relative z-10">
                        <div className="w-12 h-12 sm:w-14 sm:h-14 bg-gradient-to-br from-midnight-purple to-midnight-ethereal rounded-full flex items-center justify-center mx-auto mb-3 sm:mb-4 shadow-lg shadow-midnight-purple/30">
                          <Icon className="w-6 h-6 sm:w-7 sm:h-7 text-white" />
                        </div>
                      </div>
                      <div className="border border-midnight-purple/20 rounded-lg p-4 mt-2 bg-midnight-void/20 card-interactive">
                        <h3 className="text-base sm:text-lg font-bold mb-2" style={{ fontFamily: 'inherit' }}>{step.title}</h3>
                        <p className="text-sm sm:text-base text-midnight-silver/70">{step.description}</p>
                      </div>
                    </div>
                  </ScrollReveal>
                )
              })}
            </div>
          </div>
        </section>
      </ScrollReveal>

      {/* Recent Reviews */}
      <ScrollReveal>
        <section className="py-12 sm:py-20 relative">
          <div className="container mx-auto px-4">
            <h2 className="text-2xl sm:text-3xl font-bold text-center mb-3">What Players Say</h2>
            <p className="text-midnight-silver/60 text-center mb-8 sm:mb-12 max-w-xl mx-auto">
              Real reviews from our customers
            </p>
            <div className="max-w-3xl mx-auto">
              <Reviews />
            </div>
          </div>
        </section>
      </ScrollReveal>

      {/* Divider */}
      <div className="midnight-divider" />

      {/* Join Our Community Section (replaces testimonials) */}
      <ScrollReveal>
        <section className="py-12 sm:py-20 relative">
          <div className="container mx-auto px-4">
            <h2 className="text-2xl sm:text-3xl font-bold text-center mb-3">Join Our Community</h2>
            <p className="text-midnight-silver/60 text-center mb-8 sm:mb-12 max-w-xl mx-auto">
              Thousands of players trust Infinity Boost for their WoW needs
            </p>

            {/* Social proof stats bar */}
            <ScrollReveal delay={100}>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-4 sm:gap-6 max-w-3xl mx-auto mb-8">
                <div className="card text-center p-5 border border-midnight-purple/20">
                  <div className="text-3xl font-bold text-wow-gold mb-1">12,450+</div>
                  <div className="text-sm text-midnight-silver/60">Orders Delivered</div>
                </div>
                <div className="card text-center p-5 border border-midnight-purple/20">
                  <div className="text-3xl font-bold text-wow-gold mb-1">3,120+</div>
                  <div className="text-sm text-midnight-silver/60">Discord Members</div>
                </div>
                <div className="card text-center p-5 border border-midnight-purple/20">
                  <div className="text-3xl font-bold text-wow-gold mb-1">4.89/5.0</div>
                  <div className="text-sm text-midnight-silver/60">Average Rating</div>
                </div>
              </div>
            </ScrollReveal>

            {/* Discord CTA Card */}
            <ScrollReveal delay={200}>
              <div className="max-w-lg mx-auto">
                <div className="rounded-xl p-6 text-center border border-[#5865F2]/30" style={{ background: 'linear-gradient(135deg, rgba(88, 101, 242, 0.1) 0%, rgba(88, 101, 242, 0.05) 100%)' }}>
                  <svg className="w-12 h-12 mx-auto mb-4" viewBox="0 0 24 24" fill="#5865F2">
                    <path d="M20.317 4.37a19.791 19.791 0 0 0-4.885-1.515.074.074 0 0 0-.079.037c-.21.375-.444.864-.608 1.25a18.27 18.27 0 0 0-5.487 0 12.64 12.64 0 0 0-.617-1.25.077.077 0 0 0-.079-.037A19.736 19.736 0 0 0 3.677 4.37a.07.07 0 0 0-.032.027C.533 9.046-.32 13.58.099 18.057a.082.082 0 0 0 .031.057 19.9 19.9 0 0 0 5.993 3.03.078.078 0 0 0 .084-.028 14.09 14.09 0 0 0 1.226-1.994.076.076 0 0 0-.041-.106 13.107 13.107 0 0 1-1.872-.892.077.077 0 0 1-.008-.128 10.2 10.2 0 0 0 .372-.292.074.074 0 0 1 .077-.01c3.928 1.793 8.18 1.793 12.062 0a.074.074 0 0 1 .078.01c.12.098.246.198.373.292a.077.077 0 0 1-.006.127 12.299 12.299 0 0 1-1.873.892.077.077 0 0 0-.041.107c.36.698.772 1.362 1.225 1.993a.076.076 0 0 0 .084.028 19.839 19.839 0 0 0 6.002-3.03.077.077 0 0 0 .032-.054c.5-5.177-.838-9.674-3.549-13.66a.061.061 0 0 0-.031-.03zM8.02 15.33c-1.183 0-2.157-1.085-2.157-2.419 0-1.333.956-2.419 2.157-2.419 1.21 0 2.176 1.096 2.157 2.42 0 1.333-.956 2.418-2.157 2.418zm7.975 0c-1.183 0-2.157-1.085-2.157-2.419 0-1.333.955-2.419 2.157-2.419 1.21 0 2.176 1.096 2.157 2.42 0 1.333-.946 2.418-2.157 2.418z"/>
                  </svg>
                  <h3 className="text-xl font-bold text-white mb-2" style={{ fontFamily: 'inherit' }}>Join Our Discord</h3>
                  <p className="text-midnight-silver/70 text-sm mb-4">
                    Get support, find deals, and connect with our community of players and boosters.
                  </p>
                  <a
                    href="https://discord.gg/sNNhdhGRXB"
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-2 px-6 py-2.5 rounded-lg font-semibold text-white transition-colors"
                    style={{ backgroundColor: '#5865F2' }}
                  >
                    <svg className="w-5 h-5" fill="currentColor" viewBox="0 0 24 24">
                      <path d="M20.317 4.37a19.791 19.791 0 0 0-4.885-1.515.074.074 0 0 0-.079.037c-.21.375-.444.864-.608 1.25a18.27 18.27 0 0 0-5.487 0 12.64 12.64 0 0 0-.617-1.25.077.077 0 0 0-.079-.037A19.736 19.736 0 0 0 3.677 4.37a.07.07 0 0 0-.032.027C.533 9.046-.32 13.58.099 18.057a.082.082 0 0 0 .031.057 19.9 19.9 0 0 0 5.993 3.03.078.078 0 0 0 .084-.028c.462-.63.874-1.295 1.226-1.994a.076.076 0 0 0-.041-.106 13.107 13.107 0 0 1-1.872-.892.077.077 0 0 1-.008-.128 10.2 10.2 0 0 0 .372-.292.074.074 0 0 1 .077-.01c3.928 1.793 8.18 1.793 12.062 0a.074.074 0 0 1 .078.01c.12.098.246.198.373.292a.077.077 0 0 1-.006.127 12.299 12.299 0 0 1-1.873.892.077.077 0 0 0-.041.107c.36.698.772 1.362 1.225 1.993a.076.076 0 0 0 .084.028 19.839 19.839 0 0 0 6.002-3.03.077.077 0 0 0 .032-.054c.5-5.177-.838-9.674-3.549-13.66a.061.061 0 0 0-.031-.03z"/>
                    </svg>
                    Join Server
                  </a>
                </div>
              </div>
            </ScrollReveal>
          </div>
        </section>
      </ScrollReveal>

      {/* Divider */}
      <div className="midnight-divider" />

      {/* CTA Section */}
      <ScrollReveal>
        <section className="py-12 sm:py-20 relative overflow-hidden">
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
      </ScrollReveal>
    </div>
  )
}

export default Home
