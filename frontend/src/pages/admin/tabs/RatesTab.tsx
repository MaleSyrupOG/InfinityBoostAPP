import { Link } from 'react-router'
import PageHead from '../../../components/admin/PageHead'
import Field from '../../../components/ui/Field'
import { useAuth } from '../../../context/AuthContext'
import { adminApi, type AdvertiserTier, type LoyaltyTier, type MilestoneConfig, type ReferralReward } from '../../../services/api'
import { hasPermission } from '../../../services/api/auth'
import { QUERY_KEYS } from '../../../constants/queryKeys'
import { ROUTES } from '../../../constants/routes'
import { useWhatCounts } from '../../../hooks/useConfig'
import { counted, formatGold, formatPercent } from '../../../utils/format'
import RatesSection, { Check } from './RatesSection'

/** The order of the examples. Rates are in basis points: 100 of them are 1%. */
const EXAMPLE = 1_000_000
const EXAMPLE_IS = `Example: an order of ${formatGold(EXAMPLE)}`
const part = (rateBp: number) => formatGold((EXAMPLE * rateBp) / 10_000)
const percent = (rateBp: number) => formatPercent(rateBp / 100)
const orders = (count: number) => counted(count, 'completed order')

/** A whole number that somebody wrote, or null. */
const whole = (text: string) => (/^\d+$/.test(text.trim()) ? Number(text) : null)
/** What somebody wrote as a percentage with up to two decimals, in basis points, or null. */
const basisPoints = (text: string) => (/^\d+([.,]\d{1,2})?$/.test(text.trim()) ? Math.round(Number(text.replace(',', '.')) * 100) : null)

/** What an admin reads of their own tier, in the words of the API. */
const OF_THEIRS = 'This is what your own tier gets: another admin, or the owner, changes it.'

/** Without orders only an admin gives a tier, and it asks for no completion rate either: the form does not show it. */
const byOrders = (draft: { orders: string }) => draft.orders.trim() !== ''

function AdvertiserRates() {
  const whatCounts = useWhatCounts()
  return (
    <RatesSection<AdvertiserTier, { rate: string; orders: string; completed: string }>
      title="Advertiser Rates"
      about={`What each tier earns from the gold paid on the orders that an advertiser brings. They go up with the orders they complete in 30 days. ${whatCounts ?? ''}`.trim()}
      example={EXAMPLE_IS}
      effect="This is for orders booked from now on: existing orders keep their rate. Nobody changes tier when you save, and nobody goes down. An advertiser goes up when they complete an order and have what the tier asks for."
      what="the advertiser rates"
      queryKey={QUERY_KEYS.adminAdvertiserTiers}
      load={adminApi.getAdvertiserTiers}
      summary={(tier) => ({
        name: tier.display_name, color: tier.color, rule: tier.how_to_reach, value: percent(tier.commission_rate_bp),
        meaning: `${part(tier.commission_rate_bp)} for the advertiser, ${part(tier.platform_rate_bp)} left for the platform`,
      })}
      draftOf={(tier) => ({
        rate: String(tier.commission_rate_bp / 100), orders: tier.min_orders_30d?.toString() ?? '',
        completed: String(Math.round(tier.min_completion_rate * 10_000) / 100),
      })}
      problem={(draft, tier) => {
        const rate = basisPoints(draft.rate)
        const most = 10_000 - tier.booster_rate_bp
        const completed = basisPoints(draft.completed)
        if (!rate) return 'Write the rate as a percentage, with two decimals at most.'
        if (rate > most) return `The boosters get ${percent(tier.booster_rate_bp)} of the price, so an advertiser can get ${percent(most)} at most.`
        if (byOrders(draft) && whole(draft.orders) === null) return 'Write the completed orders as a whole number, or nothing.'
        if (byOrders(draft) && (completed === null || completed > 10_000)) return 'Write the completion rate as a percentage from 0 to 100.'
        return null
      }}
      save={(tier, draft) => adminApi.updateAdvertiserTier(tier.tier_level, {
        updated_at: tier.updated_at, commission_rate_bp: basisPoints(draft.rate)!, min_orders_30d: whole(draft.orders),
        min_completion_rate: byOrders(draft) ? basisPoints(draft.completed)! / 10_000 : tier.min_completion_rate,
      })}
    >
      {(draft, change, tier) => {
        const rate = basisPoints(draft.rate) ?? 0
        return (
          <>
            <Field label="Rate (%)" required hint={tier.is_own ? OF_THEIRS : 'Of the gold paid. On these orders no affiliate or friend is paid.'}>
              {(control) => (
                <input {...control} className="input" inputMode="decimal" disabled={tier.is_own} value={draft.rate} onChange={(e) => change({ rate: e.target.value })} />
              )}
            </Field>
            <table className="w-full text-sm" aria-label={`An order of ${formatGold(EXAMPLE)}`}>
              <caption className="text-left text-gray-400 pb-2">Of an order of {formatGold(EXAMPLE)}</caption>
              <tbody>
                {([
                  [`Boosters, ${percent(tier.booster_rate_bp)}. It cannot be changed here`, tier.booster_rate_bp, 'text-gray-300'],
                  ['Advertiser', rate, 'text-gray-300'],
                  ['Left for the platform', 10_000 - tier.booster_rate_bp - rate, rate + tier.booster_rate_bp > 10_000 ? 'text-red-400' : 'text-green-400'],
                ] as const).map(([who, bp, color]) => (
                  <tr key={who} className="border-t border-gray-800">
                    <th scope="row" className="text-left font-normal text-gray-400 py-2 pr-4">{who}</th>
                    <td className={`text-right font-medium py-2 ${color}`}>{part(bp)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {tier.tier_level === 'bronze' ? (
              <p className="text-sm text-gray-400">Every advertiser starts here.</p>
            ) : (
              <>
                <Field label="Completed Orders in 30 Days" optional hint="Empty: no orders lead to this tier, and only an admin gives it, in Users.">
                  {(control) => (
                    <input {...control} className="input" inputMode="numeric" value={draft.orders} onChange={(e) => change({ orders: e.target.value })} />
                  )}
                </Field>
                {byOrders(draft) && (
                  <Field label="Completion Rate (%)" required hint="How many of the orders that they booked in those 30 days are completed.">
                    {(control) => (
                      <input {...control} className="input" inputMode="decimal" value={draft.completed} onChange={(e) => change({ completed: e.target.value })} />
                    )}
                  </Field>
                )}
              </>
            )}
          </>
        )
      }}
    </RatesSection>
  )
}

function LoyaltyTiers() {
  const whatCounts = useWhatCounts()
  return (
    <RatesSection<LoyaltyTier, { discount: string; orders: string }>
      title="Loyalty Tiers"
      about={`What each tier gets off an order. A customer goes up with the orders that they have completed in all. ${whatCounts ?? ''}`.trim()}
      example={EXAMPLE_IS}
      effect="This is for the next orders of everybody in this tier: existing orders keep their discount. Nobody goes down. If you ask for fewer orders, a customer goes up when they complete the next one or open their dashboard."
      what="the loyalty tiers"
      queryKey={QUERY_KEYS.adminLoyaltyTiers}
      load={adminApi.getLoyaltyTiers}
      summary={(tier) => ({
        name: tier.display_name, color: tier.color,
        rule: tier.tier_level === 'bronze' ? 'From the start' : orders(tier.min_completed_orders),
        value: tier.discount_percentage ? `${formatPercent(tier.discount_percentage)} off` : 'No discount',
        meaning: `They pay ${part(10_000 - tier.discount_percentage * 100)}`,
      })}
      draftOf={(tier) => ({ discount: String(tier.discount_percentage), orders: String(tier.min_completed_orders) })}
      problem={(draft) => {
        const discount = whole(draft.discount)
        if (discount === null || discount > 100) return 'Write the discount as a whole number from 0 to 100.'
        if (whole(draft.orders) === null) return 'Write the completed orders as a whole number.'
        return null
      }}
      save={(tier, draft) => adminApi.updateLoyaltyTier(tier.tier_level, {
        updated_at: tier.updated_at, discount_percentage: whole(draft.discount)!, min_completed_orders: whole(draft.orders)!,
      })}
    >
      {(draft, change, tier) => (
        <>
          <Field label="Discount (%)" required hint={tier.is_own ? OF_THEIRS : `An order of ${formatGold(EXAMPLE)} costs them ${part(10_000 - Math.min(whole(draft.discount) ?? 0, 100) * 100)}. The boosters and the platform get their parts of that.`}>
            {(control) => (
              <input {...control} className="input" inputMode="numeric" disabled={tier.is_own} value={draft.discount} onChange={(e) => change({ discount: e.target.value })} />
            )}
          </Field>
          {tier.tier_level === 'bronze' ? (
            <p className="text-sm text-gray-400">Every customer starts here.</p>
          ) : (
            <Field label="Completed Orders" required hint="Since their first one.">
              {(control) => (
                <input {...control} className="input" inputMode="numeric" value={draft.orders} onChange={(e) => change({ orders: e.target.value })} />
              )}
            </Field>
          )}
        </>
      )}
    </RatesSection>
  )
}

interface MilestoneDraft {
  label: string
  orders: string
  type: string
  gold: string
  description: string
  icon: string
  on: boolean
  atOnce: boolean
}

/** What it gives. Only the gold can be written, and null is a gold that cannot be read. */
const rewardValue = (draft: MilestoneDraft, milestone: MilestoneConfig) =>
  draft.type === 'bonus_gold' ? whole(draft.gold) : draft.type === milestone.reward_type ? milestone.reward_value : 0

const sameOrders = (draft: MilestoneDraft, milestone: MilestoneConfig) => whole(draft.orders) === milestone.order_threshold

function Milestones() {
  const whatCounts = useWhatCounts()
  return (
    <RatesSection<MilestoneConfig, MilestoneDraft>
      title="Milestones"
      about={`A reward for the first order that a customer completes, the fifth and so on. ${whatCounts ?? ''} The gold goes to their balance, which pays their next orders.`}
      effect="Each customer gets a milestone once, with the reward of that day: whoever has it keeps what they got, and gets nothing more. Whoever has the orders and does not have it gets it when they complete the next one or open their dashboard."
      what="the milestones"
      queryKey={QUERY_KEYS.adminMilestones}
      load={adminApi.getMilestoneConfigs}
      summary={(milestone) => ({
        name: `${milestone.icon ?? ''} ${milestone.label}`.trim(), rule: orders(milestone.order_threshold), off: !milestone.is_active,
        value: milestone.reward_type === 'bonus_gold' ? formatGold(milestone.reward_value) : 'No gold',
        meaning: milestone.description ?? undefined,
      })}
      draftOf={(milestone) => ({
        label: milestone.label, orders: String(milestone.order_threshold), type: milestone.reward_type,
        gold: String(milestone.reward_value), description: milestone.description ?? '', icon: milestone.icon ?? '',
        on: milestone.is_active, atOnce: milestone.retroactive,
      })}
      problem={(draft, milestone) => {
        if (!draft.label.trim()) return 'Write how the milestone is called.'
        if (!whole(draft.orders)) return 'Write the completed orders as a whole number, 1 or more.'
        if (draft.type === 'bonus_gold' && !whole(draft.gold)) return 'Write the gold as a whole number, 1 or more.'
        // With other orders it is another limit, and the API says it. What it gives already stays
        const isAsBefore = draft.type === milestone.reward_type && whole(draft.gold) === milestone.reward_value && milestone.is_active
        if (draft.on && draft.type === 'bonus_gold' && !isAsBefore && sameOrders(draft, milestone) && whole(draft.gold)! > milestone.most_gold) return `It can give ${formatGold(milestone.most_gold)} at most: more than that, and the platform would lose gold.`
        return null
      }}
      save={(milestone, draft) => adminApi.updateMilestoneConfig(milestone.milestone, {
        updated_at: milestone.updated_at, label: draft.label.trim(), order_threshold: whole(draft.orders)!, reward_type: draft.type,
        reward_value: rewardValue(draft, milestone)!, description: draft.description, icon: draft.icon,
        is_active: draft.on, retroactive: draft.atOnce,
      })}
    >
      {(draft, change, milestone) => {
        // The customer reads the description, and the ones that come with the app say the gold.
        const saidBefore = String(milestone.reward_value)
        const gives = rewardValue(draft, milestone)
        const numbers: string[] = draft.description.replace(/[,.]/g, '').match(/\d+/g) ?? []
        const stale = milestone.reward_value > 0 && gives !== milestone.reward_value && numbers.includes(saidBefore)
        const todo = gives === 0 ? ', and this gives no gold.' : ': write the new gold here too.'
        return (
          <>
            <Field label="Name" required>
              {(control) => (
                <input {...control} className="input" maxLength={50} value={draft.label} onChange={(e) => change({ label: e.target.value })} />
              )}
            </Field>
            <Field label="Completed Orders" required hint="Since their first one.">
              {(control) => (
                <input {...control} className="input" inputMode="numeric" value={draft.orders} onChange={(e) => change({ orders: e.target.value })} />
              )}
            </Field>
            <Field label="Reward" required>
              {(control) => (
                <select {...control} className="select" value={draft.type} onChange={(e) => change({ type: e.target.value })}>
                  <option value="bonus_gold">Gold</option>
                  <option value="recognition">No gold, only the notice</option>
                  {/* Nothing makes the code, so it is only here for a milestone that already has it. */}
                  {milestone.reward_type === 'discount_code' && <option value="discount_code">Discount code (gives nothing)</option>}
                </select>
              )}
            </Field>
            {draft.type === 'bonus_gold' && (
              <Field label="Gold" required hint={sameOrders(draft, milestone) && `${formatGold(milestone.most_gold)} at most: what the platform keeps of the smallest orders that count, less what the other milestones give.`}>
                {(control) => (
                  <input {...control} className="input" inputMode="numeric" value={draft.gold} onChange={(e) => change({ gold: e.target.value })} />
                )}
              </Field>
            )}
            <Field label="What the Customer Reads" optional hint={stale ? `It still says ${saidBefore}${todo}` : undefined} warn>
              {(control) => (
                <textarea {...control} className="input" rows={3} value={draft.description} onChange={(e) => change({ description: e.target.value })} />
              )}
            </Field>
            <Field label="Icon (emoji)" optional>
              {(control) => (
                <input {...control} className="input" maxLength={10} value={draft.icon} onChange={(e) => change({ icon: e.target.value })} />
              )}
            </Field>
            <Check
              label="On" hint="One that is off is neither given nor shown. Whoever has it keeps its gold."
              checked={draft.on} onChange={(on) => change({ on })}
            />
            <Check
              label="Give it at once" hint="Whoever has the orders already gets it now, without waiting for their next visit."
              checked={draft.atOnce} onChange={(atOnce) => change({ atOnce })}
            />
          </>
        )
      }}
    </RatesSection>
  )
}

/** A large order, where the limit counts, and a small one, where it does not. */
const FRIEND_EXAMPLES = [EXAMPLE, 25_000]

/** Who gets what of an order, as the API works it out: each part without its decimals. */
function friendParts(reward: ReferralReward, rateBp: number, most: number, order: number) {
  const of = (bp: number) => Math.floor((order * bp) / 10_000)
  const boosters = of(reward.booster_rate_bp)
  const affiliate = of(reward.affiliate_rate_bp)
  const each = Math.min(of(rateBp), most)
  return { boosters, affiliate, each, platform: order - boosters - affiliate - 2 * each }
}

function FriendReward() {
  return (
    <RatesSection<ReferralReward, { rate: string; gold: string; on: boolean }>
      title="Reward for a Friend"
      about="What a customer gets for bringing somebody new, and what the new one gets too. It is a part of the gold paid for the first completed order that the friend makes themselves, and it goes to their milestone balance. An order that an advertiser books gives no reward and does not use the code up. What is left for the platform counts with the best affiliate, who can have brought the same customer."
      effect="It is for the codes that are used from now on. Whoever used a code before gets what they were promised, also if you turn it off."
      what="the reward for a friend"
      queryKey={QUERY_KEYS.adminReferralReward}
      load={() => adminApi.getReferralReward().then(({ data }) => ({ data: [data] }))}
      summary={(reward) => {
        const [large, small] = FRIEND_EXAMPLES.map((order) => friendParts(reward, reward.rate_bp, reward.max_gold, order).platform)
        return {
          name: 'Each of the two', off: !reward.is_active, value: percent(reward.rate_bp),
          rule: `Of the first completed order that the friend makes themselves, up to ${formatGold(reward.max_gold)}`,
          meaning: `Left for the platform: ${formatGold(large)} of an order of ${formatGold(FRIEND_EXAMPLES[0])}, and ${formatGold(small)} of one of ${formatGold(FRIEND_EXAMPLES[1])}`,
        }
      }}
      draftOf={(reward) => ({ rate: String(reward.rate_bp / 100), gold: String(reward.max_gold), on: reward.is_active })}
      problem={(draft, reward) => {
        const rate = basisPoints(draft.rate)
        const most = Math.floor((10_000 - reward.booster_rate_bp - reward.affiliate_rate_bp) / 2)
        if (!rate || rate > 10_000) return 'Write the rate as a percentage, with two decimals at most.'
        // Off, nobody is promised it: a rate that loses gold is why somebody turns it off.
        if (draft.on && rate > most) return `The boosters get ${percent(reward.booster_rate_bp)} of the price and an affiliate up to ${percent(reward.affiliate_rate_bp)}, so each of the two can get ${percent(most)} at most.`
        if (!whole(draft.gold)) return 'Write the most gold as a whole number, 1 or more.'
        return null
      }}
      save={(reward, draft) => adminApi.updateReferralReward({
        updated_at: reward.updated_at, rate_bp: basisPoints(draft.rate)!, max_gold: whole(draft.gold)!, is_active: draft.on,
      })}
    >
      {(draft, change, reward) => (
        <>
          <Field label="Rate for Each One (%)" required hint="Of the gold that the friend pays, after discounts and without the balance that they use.">
            {(control) => (
              <input {...control} className="input" inputMode="decimal" value={draft.rate} onChange={(e) => change({ rate: e.target.value })} />
            )}
          </Field>
          <Field label="Most Gold for Each One" required>
            {(control) => (
              <input {...control} className="input" inputMode="numeric" value={draft.gold} onChange={(e) => change({ gold: e.target.value })} />
            )}
          </Field>
          {FRIEND_EXAMPLES.map((order) => {
            const parts = friendParts(reward, basisPoints(draft.rate) ?? 0, whole(draft.gold) ?? 0, order)
            return (
              <table key={order} className="w-full text-sm" aria-label={`An order of ${formatGold(order)}`}>
                <caption className="text-left text-gray-400 pb-2">Of an order of {formatGold(order)}</caption>
                <tbody>
                  {([
                    [`Boosters, ${percent(reward.booster_rate_bp)}`, parts.boosters, 'text-gray-300'],
                    [`Affiliate of the customer, up to ${percent(reward.affiliate_rate_bp)}`, parts.affiliate, 'text-gray-300'],
                    [`The two of them, ${formatGold(parts.each)} each`, 2 * parts.each, 'text-gray-300'],
                    ['Left for the platform', parts.platform, parts.platform < 0 ? 'text-red-400' : 'text-green-400'],
                  ] as const).map(([who, gold, color]) => (
                    <tr key={who} className="border-t border-gray-800">
                      <th scope="row" className="text-left font-normal text-gray-400 py-2 pr-4">{who}</th>
                      <td className={`text-right font-medium py-2 ${color}`}>{formatGold(gold)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )
          })}
          <Check
            label="On" hint="Off, nobody can use the code of a friend, and the pages and Discord offer none."
            checked={draft.on} onChange={(on) => change({ on })}
          />
        </>
      )}
    </RatesSection>
  )
}

export default function RatesTab() {
  const { user } = useAuth()

  return (
    <div className="space-y-4 sm:space-y-6">
      <PageHead
        about={(
          <>
            What advertisers earn, and what customers get for coming back. Existing orders do not change.
            {hasPermission(user, 'VIEW_AUDIT_LOGS') && (
              <> The <Link to={ROUTES.adminSystemAudit} className="text-wow-gold hover:underline">Audit Log</Link> shows who changed what.</>
            )}
          </>
        )}
      />
      <AdvertiserRates />
      <LoyaltyTiers />
      <Milestones />
      <FriendReward />
    </div>
  )
}
