import { SlidePanel } from '../../../components/admin/shared'
import { formatDate, formatGold } from '../../../utils/admin'
import { DetailRow, orderStatusBadge, paymentStatusBadge } from './BoosterPaysHelpers'

interface EarningRow {
  id: string
  order_id: string
  order_booster_id: string | null
  order_number: string
  status: string
  service_name: string
  booster_id: string
  booster_name: string
  booster_avatar: string | null
  gold_paid: number
  booster_earnings: number
  paid_out: number
  unpaid: number
  payment_status: 'unpaid' | 'paid'
  required_boosters: number
  created_at: string
  completed_at: string | null
}

interface EarningDetailPanelProps {
  selectedEarning: EarningRow | null
  onClose: () => void
  orderGroups: Map<string, EarningRow[]>
  onMarkPaid: (orderBoosterId: string, status: 'paid' | 'unpaid') => void
  onPayAll: (orderId: string) => void
  markPaidPending: boolean
  payAllPending: boolean
}

export default function EarningDetailPanel({
  selectedEarning,
  onClose,
  orderGroups,
  onMarkPaid,
  onPayAll,
  markPaidPending,
  payAllPending,
}: EarningDetailPanelProps) {
  function earningPanelFooter(row: EarningRow) {
    const orderEntries = orderGroups.get(row.order_id) ?? []
    const hasUnpaidInOrder = orderEntries.some((e) => e.payment_status === 'unpaid')
    const isMultiBooster = row.required_boosters > 1

    return (
      <div className="flex flex-wrap gap-2">
        {row.order_booster_id && row.payment_status === 'unpaid' && (
          <button
            onClick={() => {
              onMarkPaid(row.order_booster_id!, 'paid')
              onClose()
            }}
            disabled={markPaidPending}
            className="text-sm bg-green-600 hover:bg-green-700 px-4 py-2 rounded font-medium disabled:opacity-50 transition-colors"
          >
            Mark Paid
          </button>
        )}
        {row.order_booster_id && row.payment_status === 'paid' && (
          <button
            onClick={() => {
              onMarkPaid(row.order_booster_id!, 'unpaid')
              onClose()
            }}
            disabled={markPaidPending}
            className="text-sm bg-yellow-600 hover:bg-yellow-700 px-4 py-2 rounded font-medium disabled:opacity-50 transition-colors"
          >
            Mark Unpaid
          </button>
        )}
        {isMultiBooster && hasUnpaidInOrder && row.order_booster_id && (
          <button
            onClick={() => {
              onPayAll(row.order_id)
              onClose()
            }}
            disabled={payAllPending}
            className="text-sm bg-blue-600 hover:bg-blue-700 px-4 py-2 rounded font-medium disabled:opacity-50 transition-colors"
          >
            Pay All Boosters
          </button>
        )}
        <button
          onClick={onClose}
          className="text-sm bg-gray-600 hover:bg-gray-700 px-4 py-2 rounded font-medium transition-colors ml-auto"
        >
          Close
        </button>
      </div>
    )
  }

  return (
    <SlidePanel
      isOpen={selectedEarning !== null}
      onClose={onClose}
      title="Earning Detail"
      footer={selectedEarning ? earningPanelFooter(selectedEarning) : undefined}
    >
      {selectedEarning && (
        <div className="space-y-4">
          <div className="space-y-3">
            <DetailRow label="Order" value={selectedEarning.order_number} mono />
            <DetailRow label="Service" value={selectedEarning.service_name} />
            <DetailRow label="Booster" value={selectedEarning.booster_name} />
            <DetailRow label="Order Status">
              {orderStatusBadge(selectedEarning.status)}
            </DetailRow>
            <DetailRow label="Payment Status">
              {paymentStatusBadge(selectedEarning.payment_status)}
            </DetailRow>
          </div>
          <div className="border-t border-gray-700 pt-4 space-y-3">
            <DetailRow label="Gold Paid" value={`${formatGold(selectedEarning.gold_paid)}g`} gold />
            <DetailRow label="Booster Cut" value={`${formatGold(selectedEarning.booster_earnings)}g`} gold />
            <DetailRow label="Paid Out" value={`${formatGold(selectedEarning.paid_out)}g`} green />
            <DetailRow
              label="Unpaid"
              value={`${formatGold(selectedEarning.unpaid)}g`}
              className={selectedEarning.unpaid > 0 ? 'text-red-400 font-bold' : 'text-green-400 font-bold'}
            />
          </div>
          {selectedEarning.created_at && (
            <div className="border-t border-gray-700 pt-4">
              <DetailRow label="Created" value={formatDate(selectedEarning.created_at)} />
              {selectedEarning.completed_at && (
                <DetailRow label="Completed" value={formatDate(selectedEarning.completed_at)} />
              )}
            </div>
          )}
        </div>
      )}
    </SlidePanel>
  )
}

export type { EarningRow }
