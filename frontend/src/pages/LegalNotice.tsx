import LegalPageLayout from '../components/LegalPageLayout'
import { SEO } from '../components/SEO'

const sections = [
  {
    id: 'website-info',
    title: 'Website Information',
    content: (
      <div className="space-y-2">
        <p><span className="text-gray-400">Website name:</span> Infinity Boost</p>
        <p>
          <span className="text-gray-400">Contact email:</span>{' '}
          <a href="mailto:admin@infinityboost.me" className="text-wow-gold hover:underline">
            admin@infinityboost.me
          </a>
        </p>
        <p><span className="text-gray-400">Website owner:</span> No registered fiscal address</p>
      </div>
    ),
  },
  {
    id: 'legal-framework',
    title: 'Legal Framework',
    content: (
      <p>
        In accordance with Spain's Law 34/2002 on Information Society Services and Electronic Commerce
        (LSSI-CE), Infinity Boost provides a service to connect World of Warcraft players.
      </p>
    ),
  },
  {
    id: 'service-disclaimer',
    title: 'Service Disclaimer',
    content: (
      <p>
        Users acknowledge and accept that Infinity Boost only facilitates contact between players and does
        not organize or manage any services.
      </p>
    ),
  },
  {
    id: 'governing-law',
    title: 'Governing Law and Jurisdiction',
    content: <p>Spain</p>,
  },
]

export default function LegalNotice() {
  return (
    <>
      <SEO
        title="Legal Notice"
        description="Legal Notice for Infinity Boost WoW boosting platform."
        keywords="legal notice, imprint, Infinity Boost"
      />
      <LegalPageLayout
        title="Legal Notice"
        lastUpdated="December 26, 2025"
        sections={sections}
      />
    </>
  )
}
