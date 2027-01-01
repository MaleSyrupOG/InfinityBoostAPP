import { useState } from 'react'
import type { Order, OrderPayment } from '../../services/api'
import ArrivedGold, { NOTHING_YET, missingOf, whatArrived } from '../../components/admin/ArrivedGold'
import GoldCode, { NO_CODE, PAYMENT_CODE, cameWith, saysCode } from '../../components/admin/GoldCode'
import NoSeatLeft, { seatGone } from '../../components/admin/NoSeatLeft'
import TeamFields, { missingOfTeam } from '../../components/admin/TeamFields'
import { StillToChoose } from '../../components/Choice'
import BlockTitle from '../../components/ui/BlockTitle'
import Field from '../../components/ui/Field'
import { canChangeTeam, orderTeam } from '../../utils/orderBoosters'
import { sameTeam, teamToSave, type Team } from '../../utils/team'

interface RecordPaymentFormProps {
  order: Order
  isPending: boolean
  onSave: (payment: OrderPayment) => void
  onClose: () => void
}

/** Gold of a customer that an admin has, all of what is missing or a part. If its advertiser collects it, who gave it is asked too (HandOverForm). */
export default function RecordPaymentForm({ order, isPending, onSave, onClose }: RecordPaymentFormProps) {
  const missing = { ...NOTHING_YET, amount: String(order.total_gold - order.gold_paid) }
  const [arrived, setArrived] = useState(missing)
  const [total, setTotal] = useState(String(order.total_gold))
  const [code, setCode] = useState(NO_CODE)
  const [chosenTeam, setChosenTeam] = useState<Team | null>(null)
  // Another admin changed it meanwhile: they look at it again
  const now = `${order.gold_paid} of ${order.total_gold}`, [seen, setSeen] = useState(now)
  if (seen !== now) {
    setSeen(now)
    setArrived(missing)
    setTotal(String(order.total_gold))
  }
  // A service says what it needs. Without one, whoever sets the price knows it.
  const team = canChangeTeam(order) && !order.service_id ? chosenTeam ?? orderTeam(order) : null
  const isGone = !!seatGone(order)
  const left = [...missingOf(arrived), !saysCode(code) && PAYMENT_CODE, !!team && missingOfTeam(team)]

  return (
    <div className="card p-4 sm:p-6">
      <BlockTitle id="record-payment">Record Payment</BlockTitle>
      <form
        aria-labelledby="record-payment"
        onSubmit={(e) => {
          e.preventDefault()
          onSave({
            order_id: order.id,
            ...whatArrived(arrived),
            arrived_before: order.gold_paid,
            ...cameWith(code),
            // An order that ends with its gold given back keeps its price, also if another one was written before the seat was taken
            ...(isGone ? { give_back: true } : total && parseInt(total) !== order.total_gold ? { total_gold: parseInt(total) } : {}),
            ...(team && !sameTeam(teamToSave(team), orderTeam(order)) ? { team: teamToSave(team) } : {}),
          })
        }}
        className="space-y-4"
      >
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          {!isGone && (
            <Field label="Total" optional={!order.another_prices} hint={order.another_prices ?? 'Change it if the final price is another one: what the boosters earn changes too.'}>
              {(control) => <input {...control} type="number" name="total_gold" className="input w-full" disabled={!!order.another_prices} value={total} onChange={(e) => setTotal(e.target.value)} />}
            </Field>
          )}
          <ArrivedGold value={arrived} onChange={setArrived} />
        </div>
        <NoSeatLeft order={order} />
        <GoldCode order={order} value={code} onChange={setCode} />
        {team && <TeamFields value={team} onChange={setChosenTeam} />}
        <StillToChoose names={left} />
        <div className="flex gap-2">
          <button type="button" onClick={onClose} className="btn-secondary text-sm">Cancel</button>
          <button type="submit" disabled={isPending || left.some(Boolean)} className="btn-primary text-sm">
            {isPending ? 'Saving...' : isGone ? 'Give the Gold Back' : 'Record Payment'}
          </button>
        </div>
      </form>
    </div>
  )
}
