import { useRef } from 'react'
import { Link } from 'react-router'
import { Search, Coins, Rocket } from 'lucide-react'
import { motion, useReducedMotion, useScroll, useTransform } from 'framer-motion'
import FlashSaleBanner from '../components/FlashSaleBanner'
import HiringBanner from '../components/HiringBanner'
import ScrollReveal from '../components/ScrollReveal'
import { SEO } from '../components/SEO'
import ReviewMarquee from '../components/ReviewMarquee'
import BoosterProfiles from '../components/BoosterProfiles'
import JoinDiscord from '../components/JoinDiscord'
import { ROUTES } from '../constants/routes'
import { categoryIcon } from '../utils/categories'

/** The card of what opens another page from here: a service, or a booster. The ones of a row have the same height. */
const CARD = 'block h-full card card-interactive ethereal-glow hover:border-midnight-ethereal/50 border border-midnight-purple/20 transition-all duration-300 p-4 sm:p-6'

function Home() {
  const heroRef = useRef<HTMLDivElement>(null)
  const { scrollY } = useScroll()
  const parallaxY = useTransform(scrollY, [0, 1000], [0, 300])
  const isStill = useReducedMotion()

  const features = [
    {
      iconColor: 'text-yellow-400',
      gradientFrom: 'from-yellow-500/20',
      gradientTo: 'to-amber-600/20',
      title: 'Mythic+ Dungeons',
      category: 'MYTHIC_PLUS',
      description: 'Get your weekly keys done with our professional boosters.',
    },
    {
      iconColor: 'text-red-400',
      gradientFrom: 'from-red-500/20',
      gradientTo: 'to-orange-600/20',
      title: 'Raid Boosts',
      category: 'RAID',
      description: 'Clear raids on any difficulty.',
    },
    {
      iconColor: 'text-emerald-400',
      gradientFrom: 'from-emerald-500/20',
      gradientTo: 'to-teal-600/20',
      title: 'PvP Services',
      category: 'PVP',
      description: 'Achieve any rating from 1800 to Gladiator.',
    },
  ]

  const howItWorks = [
    {
      icon: Search,
      title: 'Choose Your Service',
      description: 'Find the boost that you want. To order it, join our Discord server and sign in with Discord.',
    },
    {
      icon: Coins,
      title: 'Pay with Gold',
      description: 'Trade the gold in-game to the character that your order shows.',
    },
    {
      icon: Rocket,
      title: 'Get Boosted',
      description: 'Our boosters complete your order, and you follow it in real time.',
    },
  ]

  return (
    <div>
      <SEO
        title="WoW Boosting - Mythic+, Raids, PvP"
        description="World of Warcraft boosting services for Midnight, paid with in-game gold: Mythic+, raids, PvP, leveling, and achievements."
        keywords="WoW boost, WoW boosting, Mythic+ boost, raid boost, PvP boost, World of Warcraft, Midnight"
      />
      {/* Hero Section with Background Image */}
      <section ref={heroRef} className="relative py-20 sm:py-28 md:py-36 overflow-hidden">
        {/* Background image with parallax */}
        <motion.div
          className="absolute inset-0 bg-cover bg-center"
          style={{
            backgroundImage: 'url("/The-Singularity.jpeg")',
            y: isStill ? 0 : parallaxY,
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
              <span className="text-midnight-silver text-sm">World of Warcraft boosts for Midnight</span>
            </div>

            <h1 className="text-4xl sm:text-5xl md:text-6xl font-bold mb-6 leading-snug drop-shadow-[0_0_15px_rgba(255,215,0,0.3)]">
              <span className="text-shimmer inline-block pb-2 px-2">Infinity Boost</span>
            </h1>

            <p className="text-base sm:text-lg md:text-xl text-midnight-silver/80 mb-8 max-w-2xl mx-auto">
              Get the gear, achievements, and ratings you want for Midnight. Pay with in-game gold.
            </p>

            <div className="flex flex-col sm:flex-row justify-center gap-3 sm:gap-4">
              <Link to={ROUTES.services} className="btn-primary text-base sm:text-lg px-6 sm:px-8 py-3">Browse Services</Link>
              <JoinDiscord className="text-base sm:text-lg px-6 sm:px-8 py-3" />
            </div>
          </div>
        </div>

        {/* Bottom gradient fade */}
        <div className="absolute bottom-0 left-0 right-0 h-24 bg-gradient-to-t from-wow-bg to-transparent" />
      </section>

      {/* Promotional Banners */}
      <section className="container mx-auto px-4 -mt-8 relative z-20">
        <FlashSaleBanner />
        <HiringBanner />
      </section>

      {/* What customers wrote, if any did */}
      <ReviewMarquee />

      {/* Divider */}
      <div className="midnight-divider" />

      {/* Features Section */}
      <section className="py-12 sm:py-20 relative">
        <div className="container mx-auto px-4">
          <ScrollReveal>
            <h2 className="text-2xl sm:text-3xl font-bold text-center mb-3">Our Services</h2>
            <p className="text-midnight-silver/70 text-center mb-8 sm:mb-12 max-w-xl mx-auto">
              Professional boosting services for Midnight
            </p>
          </ScrollReveal>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 sm:gap-6">
            {features.map((feature, index) => {
              const Icon = categoryIcon(feature.category)
              return (
                <ScrollReveal key={feature.title} delay={index * 100}>
                  <Link
                    to={`${ROUTES.services}?category=${feature.category}`}
                    className={CARD}
                  >
                    <div className={`w-12 h-12 sm:w-14 sm:h-14 rounded-full bg-gradient-to-br ${feature.gradientFrom} ${feature.gradientTo} flex items-center justify-center mb-3 sm:mb-4`}>
                      <Icon className={`w-6 h-6 sm:w-7 sm:h-7 ${feature.iconColor}`} />
                    </div>
                    <h3 className="text-base sm:text-xl font-bold mb-1 sm:mb-2 text-white" style={{ fontFamily: 'inherit' }}>{feature.title}</h3>
                    <p className="text-sm sm:text-base text-midnight-silver/70">{feature.description}</p>
                  </Link>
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
            <p className="text-midnight-silver/70 text-center mb-8 sm:mb-12 max-w-xl mx-auto">
              Experienced players ready to help you achieve your goals
            </p>
            <BoosterProfiles card={CARD} />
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

      {/* Divider */}
      <div className="midnight-divider" />

      {/* CTA Section */}
      <ScrollReveal>
        <section className="py-12 sm:py-20 relative overflow-hidden">
          <div className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 w-96 h-96 bg-midnight-purple/10 rounded-full blur-3xl" />
          <div className="container mx-auto px-4 text-center relative">
            <h2 className="text-2xl sm:text-3xl font-bold mb-4 sm:mb-6">Ready for Midnight?</h2>
            <p className="text-sm sm:text-base text-midnight-silver/70 mb-6 sm:mb-8 max-w-2xl mx-auto">
              Choose a service. If what you want is not there, ask for a{' '}
              <Link to={`${ROUTES.services}?category=custom_order`} className="text-wow-gold hover:underline">Custom Order</Link>.
            </p>
            <Link to={ROUTES.services} className="btn-primary text-base sm:text-lg px-6 sm:px-8 py-3">Browse Services</Link>
          </div>
        </section>
      </ScrollReveal>
    </div>
  )
}

export default Home
