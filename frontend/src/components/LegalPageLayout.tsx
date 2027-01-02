import { useState, useEffect, useRef, ReactNode } from 'react'
import { flushSync } from 'react-dom'
import { ArrowUp, ChevronDown } from 'lucide-react'

interface LegalSection {
  id: string
  title: string
  content: ReactNode
}

interface LegalPageLayoutProps {
  title: string
  lastUpdated: string
  sections: LegalSection[]
}

function LegalPageLayout({ title, lastUpdated, sections }: LegalPageLayoutProps) {
  const [showBackToTop, setShowBackToTop] = useState(false)
  const [activeSection, setActiveSection] = useState(sections[0]?.id ?? '')
  const [tocOpen, setTocOpen] = useState(false)
  const containerRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const handleScroll = () => {
      setShowBackToTop(window.scrollY > 300)

      // Find active section based on scroll position
      for (let i = sections.length - 1; i >= 0; i--) {
        const el = document.getElementById(sections[i].id)
        if (el) {
          const rect = el.getBoundingClientRect()
          if (rect.top <= 120) {
            setActiveSection(sections[i].id)
            break
          }
        }
      }
    }

    window.addEventListener('scroll', handleScroll, { passive: true })
    return () => window.removeEventListener('scroll', handleScroll)
  }, [sections])

  const scrollToSection = (id: string) => {
    flushSync(() => setTocOpen(false))  // on a phone its list is over the text, which moves up without it
    const el = document.getElementById(id)
    if (el) {
      const offset = 80
      const top = el.getBoundingClientRect().top + window.scrollY - offset
      window.scrollTo({ top, behavior: 'smooth' })
    }
  }

  const scrollToTop = () => {
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }

  return (
    <div ref={containerRef} className="max-w-6xl mx-auto px-4 py-8 sm:py-12">
      {/* Header */}
      <div className="mb-8">
        <h1 className="text-3xl sm:text-4xl font-bold mb-2">{title}</h1>
        <p className="text-gray-400">Last updated: {lastUpdated}</p>
      </div>

      {/* On a phone the contents are over the text, closed */}
      <div className="lg:hidden mb-6 rounded-lg border border-midnight-purple/30 bg-wow-card">
        <button
          type="button"
          onClick={() => setTocOpen(!tocOpen)}
          aria-expanded={tocOpen}
          className="flex w-full items-center justify-between px-4 min-h-[44px] font-semibold"
        >
          Contents <ChevronDown className={`w-5 h-5 text-gray-400 transition-transform ${tocOpen ? 'rotate-180' : ''}`} aria-hidden="true" />
        </button>
        {tocOpen && (
          <ul className="px-1 pb-2">
            {sections.map((section) => (
              <li key={section.id}>
                <button
                  type="button"
                  onClick={() => scrollToSection(section.id)}
                  className="block w-full min-h-[44px] px-3 text-left text-sm text-midnight-silver/80 hover:text-white transition-colors"
                >
                  {section.title}
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="flex gap-8">
        {/* Sidebar TOC - desktop */}
        <aside className="hidden lg:block w-56 shrink-0">
          <nav className="sticky top-20">
            <h3 className="text-xs font-semibold text-midnight-silver/70 uppercase tracking-wider mb-3">Contents</h3>
            <ul className="space-y-1">
              {sections.map((section) => (
                <li key={section.id}>
                  <button
                    onClick={() => scrollToSection(section.id)}
                    className={`block w-full text-left text-sm py-1.5 px-3 rounded transition-colors ${
                      activeSection === section.id
                        ? 'text-wow-gold bg-wow-gold/10'
                        : 'text-midnight-silver/70 hover:text-white hover:bg-midnight-purple/10'
                    }`}
                  >
                    {section.title}
                  </button>
                </li>
              ))}
            </ul>
          </nav>
        </aside>

        {/* Main content */}
        <div className="flex-1 min-w-0">
          <div className="space-y-0">
            {sections.map((section, index) => (
              <section
                key={section.id}
                id={section.id}
                className={`py-6 px-5 sm:px-6 rounded-lg ${
                  index % 2 === 1 ? 'bg-wow-card/30' : ''
                }`}
              >
                <h2 className="text-xl font-semibold text-white mb-3">{section.title}</h2>
                <div className="text-gray-300 text-sm sm:text-base leading-relaxed">
                  {section.content}
                </div>
              </section>
            ))}
          </div>
        </div>
      </div>

      {/* Back to top button */}
      {showBackToTop && (
        <button
          onClick={scrollToTop}
          className="fixed bottom-6 right-4 lg:bottom-6 lg:right-6 bg-midnight-purple text-white p-3 rounded-full shadow-lg hover:bg-midnight-ethereal transition-colors z-30"
          aria-label="Back to top"
        >
          <ArrowUp className="w-5 h-5" />
        </button>
      )}
    </div>
  )
}

export default LegalPageLayout
