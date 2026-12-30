import { addonApi } from '../../services/api'
import GoldByMail from './GoldByMail'
import { counted } from '../../utils/format'

/** The payouts that are open and that nobody has sent, by mail with the addon. It is there without any too: the one whose gold was sent can
 *  have run out meanwhile, and its code still says it. */
export default function PayoutsToSend({ kind, open, onSaid }: { kind: 'booster' | 'advertiser'; open: number; onSaid: () => void }) {
  return (
    <section aria-labelledby="payouts-to-send" className="card p-4 sm:p-6">
      <h2 id="payouts-to-send" className="text-lg sm:text-xl font-bold">Payouts to Send</h2>
      <p className="text-sm text-gray-400 mt-1 mb-4">
        {open ? `${counted(open, 'payout is', 'payouts are')} open and not sent.` : 'No payout is open and not sent.'} The addon of the game sends the
        gold of the ones that you opened, one mail for each.
      </p>
      <GoldByMail load={() => addonApi.payouts(kind)} canCopy={open > 0} onSaid={onSaid} />
    </section>
  )
}
