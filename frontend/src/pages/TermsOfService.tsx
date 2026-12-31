import LegalPageLayout from '../components/LegalPageLayout'
import { SEO } from '../components/SEO'

const sections = [
  {
    id: 'purpose',
    title: '1. Purpose',
    content: <p>Infinity Boost connects players who want to offer assistance in World of Warcraft with players seeking help, in exchange for in-game gold.</p>,
  },
  {
    id: 'independence',
    title: '2. Independence',
    content: <p>Each user acts independently and voluntarily. Infinity Boost does not guarantee services.</p>,
  },
  {
    id: 'prohibition-real-money',
    title: '3. Prohibition of Real Money',
    content: <p>No service may be paid with real money, cryptocurrencies, or any value external to the game.</p>,
  },
  {
    id: 'advertising',
    title: '4. Advertising and Communication',
    content: <p>Announcements must be made exclusively in-game following Blizzard's rules.</p>,
  },
  {
    id: 'responsibility',
    title: '5. Responsibility',
    content: <p>Users are responsible for their actions and for complying with Blizzard's rules and EULA.</p>,
  },
  {
    id: 'risk-of-fraud',
    title: '6. Risk of Fraud',
    content: <p>The gold of an order is paid to the character that the page of the order shows: one of Infinity Boost, or the one of an advertiser who may collect it. Infinity Boost only answers for gold that was paid there. If an order is cancelled, its customer gets back all the gold that Infinity Boost received for it. If an advertiser does not hand over the gold that they collected, Infinity Boost looks at each case.</p>,
  },
  {
    id: 'intellectual-property',
    title: '7. Intellectual Property',
    content: <p>Blizzard Entertainment owns the rights to World of Warcraft. Infinity Boost is not affiliated or endorsed by Blizzard.</p>,
  },
  {
    id: 'suspension',
    title: '8. Suspension',
    content: <p>Infinity Boost may suspend accounts for violations of these Terms or Blizzard's rules.</p>,
  },
  {
    id: 'modifications',
    title: '9. Modifications',
    content: <p>These Terms may be updated at any time.</p>,
  },
  {
    id: 'acceptance',
    title: '10. Acceptance',
    content: <p>Using Infinity Boost implies full acceptance of these Terms.</p>,
  },
  {
    id: 'governing-law',
    title: '11. Governing Law and Jurisdiction',
    content: <p>Spain</p>,
  },
  {
    id: 'rewards',
    title: '12. Rewards',
    content: <><p>A reward, for a milestone or for bringing a friend, is gold added to your balance when the order that gives it is completed. It pays your next orders, and once given it is not taken back. The reward for bringing a friend is for the first completed order that the friend makes themselves, and an affiliate earns a commission on the orders that their customers make themselves. An order that an advertiser books pays only the advertiser for bringing the customer. Whoever used the code of a friend gets what they were promised that day, also if the reward changes later.</p><p className="mt-2">The commission of an affiliate is different: it is balance for their own orders, and it is taken back if all the gold of its order goes back to the customer.</p></>,
  },
  {
    id: 'contact',
    title: 'Contact',
    content: (
      <p>
        Legal contact:{' '}
        <a href="mailto:admin@infinityboost.me" className="text-wow-gold hover:underline">
          admin@infinityboost.me
        </a>
      </p>
    ),
  },
]

export default function TermsOfService() {
  return (
    <>
    <SEO
      title="Terms of Service"
      description="Terms of Service for Infinity Boost WoW boosting platform."
      keywords="terms of service, Infinity Boost, WoW boosting terms"
    />
    <LegalPageLayout
      title="Terms of Service"
      lastUpdated="December 31, 2026"
      sections={sections}
    />
    </>
  )
}
