/** Applying to be a booster, an advertiser or both. The bot asks the same in the same order and says the same (bot/apply_form.py):
 *  bot/tests/test_apply_form.py compares ASKS and WORDS with its own, so keep each one in one line. */

export type Kind = 'booster' | 'advertiser'
export const KINDS: Kind[] = ['booster', 'advertiser']
export type Choice = Kind | 'both'
export const CHOICES: Choice[] = [...KINDS, 'both']
export const kindsOf = (choice: Choice): Kind[] => (choice === 'both' ? KINDS : [choice])
export const otherThan = (kind: Kind): Kind => (kind === 'booster' ? 'advertiser' : 'booster')

/** What is asked: what both need, once, and then the part of each one. By the names of the API, but for the ones of a part, which are inside it. */
export const ASKS = {
  about: ['character_name', 'character_realm', 'region', 'experience_description', 'hours_per_week'],
  booster: ['specialties', 'raiderio_url', 'warcraftlogs_url'],
  advertiser: ['languages', 'previous_communities', 'why_join'],
} as const
export type Asked = (typeof ASKS)[keyof typeof ASKS][number]
export const CAN_BE_EMPTY: readonly Asked[] = ['raiderio_url', 'warcraftlogs_url', 'previous_communities']

/** What the texts take. */
export const SHORTEST = 20
export const LONGEST = 1000
export const LONGEST_COMMUNITIES = 300

export const WORDS = {
  title: 'Join Our Team',
  intro: 'Earn gold with us: boost, find customers, or do both.',
  question: 'How do you want to earn?',

  booster: 'Booster',
  booster_does: 'You complete the orders of the customers.',
  advertiser: 'Advertiser',
  advertiser_does: 'You find customers in the game. You do not have to boost.',
  both: 'Both',
  both_does: 'One form for both. Each one is answered on its own.',

  earn: 'What You Earn',
  booster_earns: '{rate} of the price of every order that you complete. A team shares it.',
  advertiser_earns: '{rate} of the gold paid for each order that you book, once it is completed.',
  for_your_tier: 'for your tier, and a smaller one pays you the same rate',
  keeps_its_rate: 'An order keeps the rate of the day that it was booked.',
  some: 'A part',

  steps: 'How It Works',
  step_send: 'Send your application. An admin answers it, and you read the answer in Discord.',
  booster_2: 'Roll for the orders that you want.',
  booster_3: 'Complete the order in the game, and say how it goes.',
  advertiser_2: 'Find customers in the game. They have to join our Discord server.',
  advertiser_3: 'Book their orders, on the website or with /book-order in Discord.',
  step_gold: 'An admin sends you the gold in the game, and you confirm it with its code.',

  questions: 'Questions',
  hours_question: 'Do I have to be online at set hours?',
  hours_answer: 'No. There are no hours and no minimum.',
  booster_question: 'Do I boost alone?',
  booster_answer: 'Some orders are for one booster. Others are for a team, with a leader who invites the rest.',
  advertiser_question: 'Which orders count?',
  advertiser_answer: 'For your commission, every order that you book. The ones that a customer makes do not count.',

  about_part: 'About You',
  booster_part: 'As a Booster',
  advertiser_part: 'As an Advertiser',
  character_name: 'Main Character',
  character_realm: 'Realm',
  region: 'Region',
  experience_description: 'Experience',
  experience_description_hint: 'Your keys, raids and ratings, and what you have boosted or sold before. 20 characters or more.',
  hours_per_week: 'Hours a Week',
  hours_per_week_hint: 'A number from 1 to 168.',
  specialties: 'Specialties',
  specialties_hint: 'All that you boost.',
  raiderio_url: 'Raider.io',
  raiderio_url_hint: 'The link of your character. It can be empty.',
  warcraftlogs_url: 'Warcraftlogs',
  warcraftlogs_url_hint: 'The link of your character. It can be empty.',
  languages: 'Languages',
  languages_hint: 'With commas: English, Spanish.',
  previous_communities: 'Communities',
  previous_communities_hint: 'The ones that you have worked with before. It can be empty.',
  why_join: 'Why You Want to Join',
  why_join_hint: '20 characters or more.',

  unread: "We couldn't load your applications.",
  left: 'Still missing: {names}',
  send: 'Submit Application',
  send_both: 'Submit Both Applications',
  failed: 'Failed to submit application. Please try again.',

  sent: 'Application Submitted!',
  sent_both: 'Applications Submitted!',
  next: 'What happens next?',
  next_1: 'An admin answers your application.',
  next_1_both: 'An admin answers each application on its own.',
  next_2: 'You read the answer in a private message in Discord.',
  next_3: 'If it is a yes, you get the role, and the message says how to start.',

  outside: 'Join Our Discord Server First',
  outside_text: 'An admin answers you there, and gives you your role.',
  outside_link: 'Join Discord',
  outside_button: 'I Have Joined It',
  outside_still: 'Discord does not have you in it yet. It can take a minute.',
  waiting: 'Your {kind} application waits for an answer',
  waiting_text: 'You sent it on {day}. An admin answers it, and you read the answer in a private message in Discord.',
  refused: 'Your last {kind} application was not approved',
  refused_text: 'It was answered on {day}. You can apply again now.',
  has_role: 'You are {a_kind} already',
  has_role_text: 'Your orders and your gold are in your dashboard.',
  booster_dashboard: 'Open Booster Dashboard',
  advertiser_dashboard: 'Open Advertiser Dashboard',
  other: 'You can still apply to be {a_kind}.',
  other_button: 'Apply as {a_kind}',
  only: 'So that application is not sent. Do you want to apply only as {a_kind}?',
  only_button: 'Apply only as {a_kind}',
}
export type Word = keyof typeof WORDS

/** One of them, with what it is about. */
export function say(word: Word, about: { kind?: Kind; day?: string; names?: string; rate?: string } = {}): string {
  const { kind } = about
  const said: Record<string, string | undefined> = { ...about, a_kind: kind && (kind === 'booster' ? 'a booster' : 'an advertiser') }
  return WORDS[word].replace(/\{(\w+)\}/g, (whole, name) => said[name] ?? whole)
}
export const hintOf = (asked: Asked): string | undefined => (WORDS as Record<string, string>)[`${asked}_hint`]
