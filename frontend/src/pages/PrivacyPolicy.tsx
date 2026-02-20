import LegalPageLayout from '../components/LegalPageLayout'
import { SEO } from '../components/SEO'

const sections = [
  {
    id: 'data-controller',
    title: '1. Data Controller',
    content: (
      <>
        <p>Infinity Boost, without registered fiscal address</p>
        <p className="mt-1">
          Email:{' '}
          <a href="mailto:admin@infinityboost.me" className="text-wow-gold hover:underline">
            admin@infinityboost.me
          </a>
        </p>
      </>
    ),
  },
  {
    id: 'data-collected',
    title: '2. Data Collected',
    content: (
      <ul className="list-disc list-inside space-y-1 ml-4">
        <li>Email address (for account registration)</li>
        <li>Basic profile information provided voluntarily</li>
        <li>Minimal technical data (IP address, access logs)</li>
      </ul>
    ),
  },
  {
    id: 'purpose-of-processing',
    title: '3. Purpose of Processing',
    content: (
      <ul className="list-disc list-inside space-y-1 ml-4">
        <li>Account management</li>
        <li>Security and fraud prevention</li>
        <li>User support</li>
      </ul>
    ),
  },
  {
    id: 'retention',
    title: '4. Retention',
    content: <p>Data is kept while the account is active or as necessary for legal or security purposes.</p>,
  },
  {
    id: 'user-rights',
    title: '5. User Rights (GDPR)',
    content: (
      <>
        <p>You have the right to: Access, rectification, erasure, restriction, objection, and portability.</p>
        <p className="mt-2">
          Requests:{' '}
          <a href="mailto:admin@infinityboost.me" className="text-wow-gold hover:underline">
            admin@infinityboost.me
          </a>
        </p>
      </>
    ),
  },
  {
    id: 'no-sale-of-data',
    title: '6. No Sale of Data',
    content: <p>Infinity Boost does not sell or share data with third parties except as required by law.</p>,
  },
  {
    id: 'cookies',
    title: '7. Cookies',
    content: <p>Only essential cookies for login and security. No advertising cookies are used.</p>,
  },
  {
    id: 'security',
    title: '8. Security',
    content: <p>Reasonable measures are applied to protect stored data.</p>,
  },
  {
    id: 'changes',
    title: '9. Changes',
    content: <p>This policy may be updated. Continued use implies acceptance.</p>,
  },
  {
    id: 'jurisdiction',
    title: '10. Jurisdiction',
    content: <p>Spain</p>,
  },
]

export default function PrivacyPolicy() {
  return (
    <>
      <SEO
        title="Privacy Policy"
        description="Privacy Policy for Infinity Boost WoW boosting platform."
        keywords="privacy policy, Infinity Boost, data protection"
      />
      <LegalPageLayout
        title="Privacy Policy"
        lastUpdated="December 26, 2025"
        sections={sections}
      />
    </>
  )
}
