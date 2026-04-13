import { useState } from 'react'
import { Copy, Check, Eye } from 'lucide-react'
import { SlidePanel } from '../../../components/admin/shared'
import { formatGold } from '../../../utils/admin'
import { DetailRow, historyStatusBadge, LifecycleStep } from './BoosterPaysHelpers'

interface PaymentRow {
  id: string
  booster_name: string
  admin_name: string
  amount: number
  status: string
  created_at: string
  sent_at: string | null
  confirmed_at: string | null
  payment_code?: string
}

interface PaymentDetailPanelProps {
  selectedPayment: PaymentRow | null
  onClose: () => void
  onMarkSent: (paymentId: string) => void
  markSentPending: boolean
  onCancel: (paymentId: string) => void
  cancelPending: boolean
  onViewCode: (paymentId: string) => void
  viewCodePending: boolean
  viewedCode: { paymentId: string; code: string } | null
  onViewedCodeClear: () => void
}

export default function PaymentDetailPanel({
  selectedPayment,
  onClose,
  onMarkSent,
  markSentPending,
  onCancel,
  cancelPending,
  onViewCode,
  viewCodePending,
  viewedCode,
  onViewedCodeClear,
}: PaymentDetailPanelProps) {
  const [codeCopied, setCodeCopied] = useState(false)

  const handleClose = () => {
    onClose()
    onViewedCodeClear()
    setCodeCopied(false)
  }

  function paymentPanelFooter(row: PaymentRow) {
    const canCancel = row.status === 'pending' || row.status === 'awaiting_confirmation'
    const canMarkSent = row.status === 'pending'
    const canViewCode = row.status === 'pending' || row.status === 'awaiting_confirmation'
    return (
      <div className="flex flex-wrap gap-2">
        {canMarkSent && (
          <button
            onClick={() => onMarkSent(row.id)}
            disabled={markSentPending}
            className="text-sm bg-green-600 hover:bg-green-700 px-4 py-2 rounded font-medium disabled:opacity-50 transition-colors"
          >
            {markSentPending ? 'Saving...' : 'Mark as Sent'}
          </button>
        )}
        {canViewCode && (
          <button
            onClick={() => onViewCode(row.id)}
            disabled={viewCodePending}
            className="text-sm bg-blue-600 hover:bg-blue-700 px-4 py-2 rounded font-medium disabled:opacity-50 transition-colors flex items-center gap-1"
          >
            <Eye size={14} />
            {viewCodePending ? 'Loading...' : 'View Code'}
          </button>
        )}
        {canCancel && (
          <button
            onClick={() => onCancel(row.id)}
            disabled={cancelPending}
            className="text-sm bg-red-600 hover:bg-red-700 px-4 py-2 rounded font-medium disabled:opacity-50 transition-colors"
          >
            {cancelPending ? 'Cancelling...' : 'Cancel Payment'}
          </button>
        )}
        <button
          onClick={handleClose}
          className="text-sm bg-gray-600 hover:bg-gray-700 px-4 py-2 rounded font-medium transition-colors ml-auto"
        >
          Close
        </button>
      </div>
    )
  }

  return (
    <SlidePanel
      isOpen={selectedPayment !== null}
      onClose={handleClose}
      title="Payment Detail"
      footer={selectedPayment ? paymentPanelFooter(selectedPayment) : undefined}
    >
      {selectedPayment && (
        <div className="space-y-4">
          {/* Lifecycle Timeline */}
          <div className="bg-wow-accent rounded-lg p-4">
            <h4 className="text-xs font-semibold text-gray-400 uppercase tracking-wider mb-3">Payment Lifecycle</h4>
            <div className="space-y-3">
              <LifecycleStep
                label="Created"
                actor={selectedPayment.admin_name}
                timestamp={selectedPayment.created_at}
                reached
                active={selectedPayment.status === 'pending'}
              />
              <LifecycleStep
                label="Sent"
                actor={selectedPayment.admin_name}
                timestamp={selectedPayment.sent_at}
                reached={!!selectedPayment.sent_at}
                active={selectedPayment.status === 'awaiting_confirmation'}
              />
              <LifecycleStep
                label="Confirmed"
                actor={selectedPayment.booster_name}
                timestamp={selectedPayment.confirmed_at}
                reached={selectedPayment.status === 'confirmed'}
                active={selectedPayment.status === 'confirmed'}
              />
            </div>
            {selectedPayment.status === 'pending' && (
              <p className="text-xs text-yellow-400 mt-3">Mark as Sent to proceed</p>
            )}
            {selectedPayment.status === 'awaiting_confirmation' && (
              <p className="text-xs text-yellow-400 mt-3">Waiting for booster to confirm with code</p>
            )}
            {selectedPayment.status === 'confirmed' && (
              <p className="text-xs text-green-400 mt-3">Payment complete</p>
            )}
            {(selectedPayment.status === 'cancelled' || selectedPayment.status === 'expired') && (
              <p className="text-xs text-red-400 mt-3">Payment {selectedPayment.status}</p>
            )}
          </div>

          {/* Payment Code (shown after View Code click) */}
          {viewedCode && viewedCode.paymentId === selectedPayment.id && (
            <div className="p-4 bg-wow-accent rounded-lg text-center">
              <p className="text-sm text-gray-400 mb-2">Payment Code</p>
              <div className="flex items-center justify-center gap-2">
                <span className="text-2xl font-mono font-bold text-wow-gold tracking-wider">
                  {viewedCode.code}
                </span>
                <button
                  onClick={() => {
                    navigator.clipboard.writeText(viewedCode.code)
                    setCodeCopied(true)
                    setTimeout(() => setCodeCopied(false), 2000)
                  }}
                  className="p-2 hover:bg-gray-600 rounded transition-colors"
                  title="Copy to clipboard"
                >
                  {codeCopied ? (
                    <Check size={16} className="text-green-400" />
                  ) : (
                    <Copy size={16} className="text-gray-400" />
                  )}
                </button>
              </div>
            </div>
          )}

          <div className="space-y-3">
            <DetailRow label="Booster" value={selectedPayment.booster_name} />
            <DetailRow label="Amount" value={`${formatGold(selectedPayment.amount)}g`} gold />
            <DetailRow label="Status">{historyStatusBadge(selectedPayment.status)}</DetailRow>
          </div>
        </div>
      )}
    </SlidePanel>
  )
}

export type { PaymentRow }
