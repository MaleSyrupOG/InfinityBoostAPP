import { formatGold } from '../../../utils/format'
import { copy } from '../../../utils/copy'
import { useState } from 'react'
import { Copy, Check, Eye } from 'lucide-react'
import { SlidePanel } from '../../../components/admin/shared'
import { ANOTHER_ADMIN_PAYS, paysThemselves } from '../../../utils/permissions'
import { DetailRow, historyStatusBadge, LifecycleStep } from './BoosterPaysHelpers'

import type { AdminPayout as PaymentRow } from '../../../services/api/payments'

interface PaymentDetailPanelProps {
  selectedPayment: PaymentRow | null
  onClose: () => void
  currentAdmin: { id: string; is_owner?: boolean } | null
  onAction: (id: string, action: 'send' | 'cancel' | 'renew') => void
  updating: boolean
  onViewCode: (paymentId: string) => void
  viewCodePending: boolean
  viewedCode: { paymentId: string; code: string } | null
  onViewedCodeClear: () => void
}

export default function PaymentDetailPanel({
  selectedPayment,
  onClose,
  currentAdmin,
  onAction,
  updating,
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
    const owner = currentAdmin?.id === row.admin_id
    const draft = row.status === 'pending'
    const canViewCode = owner && (draft || row.status === 'awaiting_confirmation')
    const canRenew = owner && row.status === 'expired' && !!row.sent_at
    return (
      <div className="flex flex-wrap gap-2">
        {draft && (paysThemselves(currentAdmin, row.booster_id) ? (
          <p className="w-full text-sm text-gray-400">{ANOTHER_ADMIN_PAYS}</p>
        ) : (
          <button
            onClick={() => onAction(row.id, 'send')}
            disabled={updating}
            className="text-sm bg-green-600 hover:bg-green-700 px-4 py-2 rounded font-medium disabled:opacity-50 transition-colors"
          >
            {updating ? 'Saving...' : 'Mark as Sent'}
          </button>
        ))}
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
        {canRenew && (
          <button
            onClick={() => onAction(row.id, 'renew')}
            disabled={updating}
            className="text-sm bg-blue-600 hover:bg-blue-700 px-4 py-2 rounded font-medium disabled:opacity-50"
          >
            Renew Code
          </button>
        )}
        {draft && (
          <button
            onClick={() => {
              if (window.confirm('Only cancel if no gold was sent. Return these orders to the payout queue?')) {
                onAction(row.id, 'cancel')
              }
            }}
            disabled={updating}
            className="text-sm bg-red-600 hover:bg-red-700 px-4 py-2 rounded font-medium disabled:opacity-50 transition-colors"
          >
            Cancel Draft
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
          <div className="space-y-3">
            <DetailRow label="Booster" value={selectedPayment.booster_name} />
            <DetailRow label="Orders" value={selectedPayment.order_numbers?.join(', ') || 'Manual payout'} />
            <DetailRow label="Amount" value={`${formatGold(selectedPayment.amount)}`} gold />
            <DetailRow label="Status">{historyStatusBadge(selectedPayment.status)}</DetailRow>
          </div>

          {selectedPayment.wrong_amount && (
            <p role="alert" className="text-sm text-red-400 bg-red-500/10 border border-red-500/30 rounded-lg p-3">
              {selectedPayment.booster_name} says that they got another amount: {selectedPayment.wrong_amount}
              {selectedPayment.status !== 'confirmed' && (
                <span className="block text-gray-400 mt-1">
                  The gold was sent, so this payout cannot be cancelled. If some is missing, send the difference: they confirm it
                  when it is right.
                </span>
              )}
            </p>
          )}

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
                terminal={['expired', 'cancelled'].includes(selectedPayment.status)}
                actor={selectedPayment.admin_name}
                timestamp={selectedPayment.sent_at}
                reached={!!selectedPayment.sent_at}
                active={selectedPayment.status === 'awaiting_confirmation'}
              />
              <LifecycleStep
                label="Confirmed"
                terminal={['expired', 'cancelled'].includes(selectedPayment.status)}
                actor={selectedPayment.booster_name}
                timestamp={selectedPayment.confirmed_at}
                reached={selectedPayment.status === 'confirmed'}
                active={selectedPayment.status === 'confirmed'}
              />
            </div>
            {selectedPayment.status === 'pending' && (
              <p className="text-xs text-yellow-400 mt-3">Deliver the gold once, then mark it as sent. The booster can confirm receipt with the code.</p>
            )}
            {selectedPayment.status === 'awaiting_confirmation' && (
              <p className="text-xs text-yellow-400 mt-3">Gold marked as sent. Wait for the booster to confirm. Do not send gold again.</p>
            )}
            {selectedPayment.status === 'confirmed' && (
              <p className="text-xs text-green-400 mt-3">Payment complete</p>
            )}
            {selectedPayment.status === 'cancelled' && (
              <p className="text-sm text-amber-400 mt-3">
                {selectedPayment.sent_at
                  ? 'This attempt was cancelled after it was marked sent. Check the in-game trade and other attempts for this order before sending any gold.'
                  : 'Cancelled attempt. This code did not record a payout.'}
              </p>
            )}
            {selectedPayment.status === 'expired' && (
              <p className="text-sm text-amber-400 mt-3">
                {selectedPayment.sent_at
                  ? 'Gold was marked as sent. The initiating admin can renew the code. Do not send gold again.'
                  : 'This code expired before being marked as sent.'}
              </p>
            )}
          </div>

          {/* Payment Code (shown after View Code click) */}
          {viewedCode && viewedCode.paymentId === selectedPayment.id &&
            ['pending', 'awaiting_confirmation'].includes(selectedPayment.status) && (
            <div className="p-4 bg-wow-accent rounded-lg text-center">
              <p className="text-sm text-gray-400 mb-2">Payment Code</p>
              <div className="flex items-center justify-center gap-2">
                <span className="text-2xl font-mono font-bold text-wow-gold tracking-wider">
                  {viewedCode.code}
                </span>
                <button
                  onClick={async () => {
                    if (!await copy('Code', viewedCode.code)) return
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

        </div>
      )}
    </SlidePanel>
  )
}

export type { PaymentRow }
