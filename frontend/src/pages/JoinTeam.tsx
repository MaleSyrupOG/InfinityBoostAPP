import { useEffect, useRef, useState, type ReactNode } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router'
import ApplicationForm, { NOTHING, type Written } from '../components/ApplicationForm'
import Avatar from '../components/Avatar'
import InfinityLoader from '../components/InfinityLoader'
import { SEO } from '../components/SEO'
import ServerFirst from '../components/ServerFirst'
import { SignIn } from '../components/SignInFirst'
import TierTable from '../components/TierTable'
import { FailedQuery } from '../components/ui/QueryError'
import { QUERY_KEYS, ROUTES } from '../constants'
import { useAuth } from '../context/AuthContext'
import { useAsked } from '../hooks/useAsked'
import { useAdvertiserRates, useBoosterShare, useWhatCounts } from '../hooks/useConfig'
import { applicationsApi, type ApplicationState } from '../services/api'
import { CHOICES, kindsOf, otherThan, say, WORDS, type Choice, type Kind } from '../utils/applications'
import { formatDate } from '../utils/format'

/** What each one is about after it is approved, step by step. */
const STEPS: Record<Kind, string[]> = {
  booster: [WORDS.step_send, WORDS.booster_2, WORDS.booster_3, WORDS.step_gold],
  advertiser: [WORDS.step_send, WORDS.advertiser_2, WORDS.advertiser_3, WORDS.step_gold],
}
const canBeSent = ({ state }: ApplicationState) => state === 'open' || state === 'refused'

/** One page to be a booster, an advertiser or both. The choice is in its address, and opens the form in place, or says why there is none. */
export default function JoinTeam() {
  const { filters, ask } = useAsked('as')
  const asked = CHOICES.find((one) => one === filters.as)
  const [choice, setChoice] = useState(asked)  // the address changes a moment later, and what was pressed cannot wait for it
  useEffect(() => setChoice(asked), [asked])
  const [written, setWritten] = useState<Written>(NOTHING)
  const frame = useRef<HTMLElement>(null)

  const choose = (one: Choice) => {
    setChoice(one)
    ask({ as: one })
  }

  return (
    <div className="container mx-auto px-4 py-8 sm:py-12 max-w-6xl">
      <SEO
        title="Join Our Team | Become a WoW Booster or Advertiser"
        description="Join Infinity Boost as a booster, an advertiser or both. Boosters complete the orders, advertisers find the customers, and both are paid with in-game gold."
        keywords="become WoW booster, become WoW advertiser, join boosting team, booster application, advertiser application"
      />
      <h1 className="text-3xl sm:text-4xl font-bold text-center">{WORDS.title}</h1>
      <p className="text-balance text-gray-400 text-center mt-3 mb-8">{WORDS.intro}</p>

      <fieldset>
        <legend className="font-bold mb-3">{WORDS.question}</legend>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          {CHOICES.map((one) => (
            <label
              key={one}
              className={`card flex items-start gap-3 p-4 cursor-pointer transition-colors has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-wow-gold ${
                one === choice ? 'border-wow-gold bg-wow-gold/10' : 'hover:border-wow-gold/50'
              }`}
            >
              <input
                type="radio"
                name="as"
                value={one}
                checked={one === choice}
                onChange={() => choose(one)}
                aria-labelledby={`as-${one}`}
                aria-describedby={`as-${one}-does`}
                className="accent-wow-gold w-5 h-5 mt-0.5 shrink-0"
              />
              <span>
                <span id={`as-${one}`} className="block font-bold">{WORDS[one]}</span>
                <span id={`as-${one}-does`} className="block text-sm text-gray-400">{WORDS[`${one}_does`]}</span>
              </span>
            </label>
          ))}
        </div>
      </fieldset>

      {choice && (
        <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)] gap-6 items-start mt-6">
          <section ref={frame} tabIndex={-1} aria-label="Your application" className="card p-4 sm:p-6 focus:outline-none empty:hidden">
            <Frame
              choice={choice}
              onChoose={(kind) => {
                choose(kind)
                frame.current?.focus()  // the button that was pressed goes away
              }}
              written={written}
              onWrite={(change) => setWritten((before) => ({ ...before, ...change }))}
            />
          </section>
          <About choice={choice} />
        </div>
      )}
    </div>
  )
}

interface FrameProps {
  choice: Choice
  onChoose: (kind: Kind) => void
  written: Written
  onWrite: (change: Partial<Written>) => void
}

/** The form, or what comes before it, in the same place for each choice. */
function Frame({ choice, onChoose, written, onWrite }: FrameProps) {
  const { user, isAuthenticated, isLoading, isUnread } = useAuth()
  const queryClient = useQueryClient()
  const [sent, setSent] = useState<Kind[]>([])
  const kinds = kindsOf(choice)

  const query = useQuery({ queryKey: QUERY_KEYS.myApplications, queryFn: () => applicationsApi.mine(), enabled: !!user?.is_guild_member })
  const states = query.data?.data

  if (isUnread) return null  // the page says over it that it is not known who they are (Layout.tsx)
  if (!isLoading && !isAuthenticated) {
    return <div className="py-6 text-center"><SignIn title="h2">You need an account to apply. We bring you back here after you sign in.</SignIn></div>
  }
  if (!user) return <Waits />

  const who = (
    <div className="flex items-center gap-3 mb-6">
      <Avatar src={user.discord_avatar} name={user.discord_username} />
      <span className="min-w-0 break-words font-medium">{user.discord_username}</span>
    </div>
  )
  if (!user.is_guild_member) return <>{who}<ServerFirst title="h2">{WORDS.outside_text}</ServerFirst></>
  if (query.isLoadingError) return <FailedQuery query={query} what="your applications" />
  if (!states) return <Waits />

  const blocked = kinds.filter((kind) => !canBeSent(states[kind]))
  if (kinds.every((kind) => sent.includes(kind) && states[kind].state === 'waiting')) return <>{who}<Sent both={kinds.length > 1} /></>
  if (blocked.length > 0) {
    const free = choice === 'both' ? kinds.find((kind) => canBeSent(states[kind])) : [otherThan(choice)].find((kind) => canBeSent(states[kind]))
    return (
      <>
        {who}
        <div className="space-y-6">{blocked.map((kind) => <Blocked key={kind} kind={kind} is={states[kind]} />)}</div>
        {free && (
          <div className="mt-6 pt-6 border-t border-gray-700">
            <p className="text-gray-300 mb-4">{say(choice === 'both' ? 'only' : 'other', { kind: free })}</p>
            <button type="button" className="btn-primary" onClick={() => onChoose(free)}>{say(choice === 'both' ? 'only_button' : 'other_button', { kind: free })}</button>
          </div>
        )}
      </>
    )
  }
  return (
    <>
      {who}
      {kinds.filter((kind) => states[kind].state === 'refused').map((kind) => (
        <div key={kind} role="note" className="rounded-lg border border-yellow-500/30 bg-yellow-500/5 p-4 mb-4 text-sm">
          <p className="font-medium text-yellow-400">{say('refused', { kind })}</p>
          <p className="text-gray-300">{say('refused_text', { day: dayOf(states[kind].answered_at ?? states[kind].applied_at) })}</p>
        </div>
      ))}
      {/* What the API said of one choice is not of another */}
      <ApplicationForm
        key={choice}
        kinds={kinds}
        written={written}
        onWrite={onWrite}
        onSent={(saved) => {
          setSent((before) => [...before, ...kinds])
          const now = Object.fromEntries(kinds.map((kind) => [kind, { state: 'waiting', applied_at: saved[kind]?.created_at ?? null, answered_at: null }]))
          queryClient.setQueryData<typeof query.data>(QUERY_KEYS.myApplications, (before) => before && { ...before, data: { ...before.data, ...now } })
        }}
        onRefused={() => void query.refetch()}
      />
    </>
  )
}

const dayOf = (at: string | null) => (at ? formatDate(at) : '—')
const Waits = () => <div className="flex justify-center py-12"><InfinityLoader size="lg" color="gold" /></div>

/** One that cannot be sent now, and why. */
function Blocked({ kind, is: { state, applied_at } }: { kind: Kind; is: ApplicationState }) {
  const isTheirs = state === 'has_role'
  return (
    <div>
      <h2 className="text-2xl font-bold">{say(isTheirs ? 'has_role' : 'waiting', { kind })}</h2>
      <p className="mt-2 text-gray-400">{isTheirs ? WORDS.has_role_text : say('waiting_text', { day: dayOf(applied_at) })}</p>
      {/* A whole load: this page can have been open since before they had the role, and the dashboard would send them home */}
      {isTheirs && (
        <a href={kind === 'booster' ? ROUTES.booster : ROUTES.advertiser} className="inline-block mt-2 text-wow-gold hover:underline">
          {WORDS[`${kind}_dashboard`]}
        </a>
      )}
    </div>
  )
}

function Sent({ both }: { both: boolean }) {
  const title = useRef<HTMLHeadingElement>(null)
  // The form was longer than this, and its button is gone
  useEffect(() => title.current?.focus(), [])
  return (
    <>
      <h2 ref={title} tabIndex={-1} className="text-2xl font-bold scroll-mt-24 focus:outline-none">{both ? WORDS.sent_both : WORDS.sent}</h2>
      <h3 className="mt-6 mb-2 font-bold">{WORDS.next}</h3>
      <Steps steps={[both ? WORDS.next_1_both : WORDS.next_1, WORDS.next_2, WORDS.next_3]} />
    </>
  )
}

const Steps = ({ steps }: { steps: string[] }) => (
  <ol className="list-decimal pl-5 space-y-1 text-sm text-gray-300">{steps.map((step) => <li key={step}>{step}</li>)}</ol>
)

/** What they earn, how it works and what is asked the most, of what they have chosen. */
function About({ choice }: { choice: Choice }) {
  const kinds = kindsOf(choice), share = useBoosterShare(), tiers = useAdvertiserRates(), whatCounts = useWhatCounts(WORDS.for_your_tier)
  const earns: Record<Kind, ReactNode> = {
    booster: <p>{say('booster_earns', { rate: share ?? WORDS.some })}</p>,
    advertiser: (
      <>
        <p>{say('advertiser_earns', { rate: WORDS.some })}</p>
        {tiers.length > 0 && (
          <>
            <div className="my-3">
              <TierTable name={WORDS.earn} tiers={tiers.map(({ tier, name, rate_display, how_to_reach }) => ({ tier, name, commission: rate_display, needs: how_to_reach }))} />
            </div>
            <p>{whatCounts} {WORDS.keeps_its_rate}</p>
            <p className="mt-3 text-gray-400">
              The <Link to={ROUTES.affiliate} className="text-wow-gold hover:underline">affiliate program</Link> is a separate one, with its own tiers.
            </p>
          </>
        )}
      </>
    ),
  }
  /** With the two, each part says whose it is. */
  const ofEach = (part: (kind: Kind) => ReactNode) => kinds.map((kind) => (
    <div key={kind}>
      {kinds.length > 1 && <h3 className="font-bold text-white mb-1">{WORDS[kind]}</h3>}
      {part(kind)}
    </div>
  ))

  return (
    <aside aria-label={`About it: ${WORDS[choice]}`} className="card p-4 sm:p-6 space-y-6 text-sm text-gray-300">
      <section className="space-y-3"><h2 className="text-lg sm:text-xl font-bold text-white">{WORDS.earn}</h2>{ofEach((kind) => earns[kind])}</section>
      <section className="space-y-3"><h2 className="text-lg sm:text-xl font-bold text-white">{WORDS.steps}</h2>{ofEach((kind) => <Steps steps={STEPS[kind]} />)}</section>
      <section className="space-y-3">
        <h2 className="text-lg sm:text-xl font-bold text-white">{WORDS.questions}</h2>
        <dl className="space-y-3">
          {(['hours', ...kinds] as const).map((one) => (
            <div key={one}>
              <dt className="font-bold text-white">{WORDS[`${one}_question`]}</dt>
              <dd>{WORDS[`${one}_answer`]}</dd>
            </div>
          ))}
        </dl>
      </section>
    </aside>
  )
}
