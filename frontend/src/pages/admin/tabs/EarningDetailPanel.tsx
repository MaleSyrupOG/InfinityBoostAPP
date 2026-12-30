import { Link } from 'react-router'
import { ROUTES } from '../../../constants/routes'
import { formatDateTime, formatGold } from '../../../utils/format'
import { SlidePanel } from '../../../components/admin/shared'
import StatusBadge from '../../../components/ui/StatusBadge'
import { DetailRow, paymentStatusBadge } from './BoosterPaysHelpers'

interface EarningRow {
  id: string
  order_id: string
  order_booster_id: string | null
  order_number: string
  run_number?: number | null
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
  payout_status?: string | null
  required_boosters: number
  created_at: string
  completed_at: string | null
}

interface EarningDetailPanelProps {
  selectedEarning: EarningRow | null
  onClose: () => void
}

export default function EarningDetailPanel({ selectedEarning, onClose }: EarningDetailPanelProps) {
  return (
    <SlidePanel
      isOpen={selectedEarning !== null}
      onClose={onClose}
      title="Earning Detail"
    >
      {selectedEarning && (
        <div className="space-y-4">
          <div className="space-y-3">
            <DetailRow label={selectedEarning.run_number ? 'Raid run' : 'Order'} value={selectedEarning.order_number} mono />
            {!!selectedEarning.run_number && (
              <Link to={ROUTES.adminRaidRun(selectedEarning.run_number)} className="text-sm text-wow-gold hover:underline">See the run</Link>
            )}
            <DetailRow label="Service" value={selectedEarning.service_name} />
            <DetailRow label="Booster" value={selectedEarning.booster_name} />
            <DetailRow label="Order Status">
              <StatusBadge status={selectedEarning.status} />
            </DetailRow>
            <DetailRow label="Payment Status">
              {paymentStatusBadge(selectedEarning.payment_status, selectedEarning.payout_status)}
            </DetailRow>
          </div>
          <div className="border-t border-gray-700 pt-4 space-y-3">
            <DetailRow label="Gold Paid" value={`${formatGold(selectedEarning.gold_paid)}`} gold />
            <DetailRow label="Booster Cut" value={`${formatGold(selectedEarning.booster_earnings)}`} gold />
            <DetailRow label="Paid Out" value={`${formatGold(selectedEarning.paid_out)}`} green />
            <DetailRow
              label="Unpaid"
              value={`${formatGold(selectedEarning.unpaid)}`}
              className={selectedEarning.unpaid > 0 ? 'text-red-400 font-bold' : 'text-green-400 font-bold'}
            />
          </div>
          {selectedEarning.created_at && (
            <div className="border-t border-gray-700 pt-4">
              <DetailRow label="Created" value={formatDateTime(selectedEarning.created_at)} />
              {selectedEarning.completed_at && (
                <DetailRow label="Completed" value={formatDateTime(selectedEarning.completed_at)} />
              )}
            </div>
          )}
        </div>
      )}
    </SlidePanel>
  )
}

export type { EarningRow }
