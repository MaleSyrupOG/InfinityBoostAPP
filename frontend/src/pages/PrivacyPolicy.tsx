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
      <>
        <ul className="list-disc pl-5 space-y-1">
          <li>From Discord, when you sign in: your ID, your name, your picture and your roles in our server, which we read again every few minutes. Discord is the only way to sign in, and it does not give us your email address.</li>
          <li>If you write them in Settings: an email address, for the notices of your orders, and your Battle.net tag. You can take them off there.</li>
          <li>Your orders: the character, its realm, class, faction and region, your notes, the history of the order and the pictures of its progress.</li>
          <li>What you write or send: reviews, disputes and their files, applications to join the team, saved characters and orders, and our Discord tickets. When a ticket closes, a copy of it can be kept in our Discord server. The website keeps where that copy is, and who opened the ticket and who closed it if they have an account here.</li>
          <li>If you are a booster or an advertiser: your characters, your rolls, your rating, your profile and the warnings that you got.</li>
          <li>Who gave you the code that you used, if somebody did, and your balance.</li>
          <li>Your IP address, with your sign-ins, your orders and what you change on the website.</li>
          <li>Which browser you use, with your orders and with the notices if you turn them on, and the address that it gives us to send them.</li>
          <li>The logs of the server keep when each kind of page was asked for, its result and the errors, with our internal numbers of accounts and orders. We take out names, Discord IDs, IP and email addresses, and what was searched. They drop their oldest part when they are full.</li>
        </ul>
        <p className="mt-2">We also make an account before you sign in here, with your Discord ID and, if we have them, your name and your picture: if you use our bot to order or to get or use a code, if we accept your application, if somebody books an order for you or you book one for somebody else, or if you have the Booster role in our server.</p>
      </>
    ),
  },
  {
    id: 'purpose-of-processing',
    title: '3. Purpose of Processing',
    content: (
      <ul className="list-disc pl-5 space-y-1">
        <li>Account management</li>
        <li>Security and fraud prevention</li>
        <li>User support</li>
        <li>Your orders, and the notices about them</li>
        <li>Our own statistics</li>
      </ul>
    ),
  },
  {
    id: 'retention',
    title: '4. Retention',
    content: (
      <>
        <p>Your account, your orders and what is saved with them stay until somebody deletes them. A support ticket in Discord that we answered closes by itself after 48 hours without a message, and the channel of a raid run is deleted a day after it ends. You can delete your notices, your saved characters and your saved orders yourself.</p>
        <p className="mt-2">If you ask us to delete your data, an admin does it once nothing of yours is open, for example an order or a dispute. Your name, picture, email address, Battle.net tag, Discord ID and IP addresses, your characters, what you wrote, your applications, and your files and pictures are deleted. The orders and their figures stay without them, under "Deleted user", and of your reviews only the stars. You also lose the balance that you have left, and you are taken out of our Discord server. It cannot be undone. If you sign in again, you start as somebody new.</p>
        <p className="mt-2">These are not deleted with it: your messages in Discord, the messages of our bot there that name you, our tickets there and the copies of them, which an admin deletes by hand if you ask; what our addon saved on the computer of a booster, an advertiser or an admin; and the logs of the server, which drop their oldest part when they are full. The monitoring of the server keeps for 30 days how many times each kind of page was asked for, and not who asked for it.</p>
        <p className="mt-2">We keep copies of our data for about 30 days, to bring it back if the server fails. Somebody who was deleted stays in them until then, and is deleted again if one is used.</p>
      </>
    ),
  },
  {
    id: 'user-rights',
    title: '5. User Rights (GDPR)',
    content: (
      <>
        <p>You have the right to: Access, rectification, erasure, restriction, objection, and portability. You can change your email address and your Battle.net tag in Settings. For anything else, ask us in Discord. You can also complain to the data protection authority of your country.</p>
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
    id: 'who-sees-your-data',
    title: '6. Who Sees Your Data',
    content: (
      <>
        <p>We do not sell your data. These are the others who see a part of it:</p>
        <ul className="list-disc pl-5 space-y-1 mt-2">
          <li>Our boosters see the orders that wait for one, with your character and your notes. The ones who do your order, and the advertiser who booked it, see your Discord name and picture and its pictures too. Its boosters also read the disputes about it, with their files.</li>
          <li>Our boosters, advertisers and admins can use an addon in the game. It keeps on their own computer your character, your order and what you sent each other in the game. We cannot delete it from there.</li>
          <li>Discord has our tickets, our messages and the channels of the orders. The pictures of people on this website come from Discord too: your browser connects to it when you open the website, so Discord sees your IP address, also if you have no account.</li>
          <li>The company that hosts this website, the service that sends our emails, if you wrote an address, and the maker of your browser, which delivers the notices on your device if you turned them on.</li>
          <li>A partner who books an order for you sees that order. The friend whose code you used sees your Discord name. An affiliate whose code you used sees the first four letters of it, when you used the code and how many of your orders counted for them.</li>
          <li>If you buy a seat in a raid run, the others who go in it see your character and your seat, in the Discord channel of the run.</li>
          <li>Anybody can read the reviews that you leave public, with your Discord name, and the profiles of the boosters.</li>
        </ul>
        <p className="mt-2">We also give it if the law asks us to.</p>
      </>
    ),
  },
  {
    id: 'cookies',
    title: '7. Cookies',
    content: <p>This website uses no cookies. Your browser keeps these things in its own storage: your sign-in, which ends when you sign out, when you leave the page open for 30 minutes without using it, after 7 days without coming back, and always 30 days after you signed in; the code of the link that brought you, for 30 days; your region and the notices that you closed; what you wrote in a custom order until you sign in; a number that stops an order from being made twice; and the files of the website, to open it faster. None of it is used to show you adverts.</p>,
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
        lastUpdated="January 1, 2027"
        sections={sections}
      />
    </>
  )
}
