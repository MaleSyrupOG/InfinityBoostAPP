import PaymentDeadline from './PaymentDeadline'
import TradeStep from './TradeStep'
import StatusBadge from './ui/StatusBadge'
import { useRef, useEffect } from 'react'
import { useNavigate } from 'react-router'
import type { PayTo, Service, SavedCharacter } from '../services/api'
import { isPaidWithBalance, orderPrice } from '../utils/format'

interface OrderDetails {
  character_name: string
  character_realm: string
  faction: string
  total_gold: number
  needs_price?: boolean
  paid_with_balance?: boolean
  /** Of this order. The balance of the customer changes when it is created. */
  affiliate_balance_used?: number
  loyalty_discount_display?: string | null
  payment_due_at?: string | null
  pay_to?: PayTo | null
  required_boosters?: number
}

interface OrderConfirmationProps {
  service: Service
  region: string
  orderNumber: string
  verificationCode: string | null
  codeCopied: boolean
  onCodeCopy: () => void
  orderDetails: OrderDetails
  discountAmount: number
  formatGold: (amount: number) => string
  onClose: () => void
  // Update character prompt
  showUpdatePrompt: boolean
  selectedCharacterId: string | null
  selectedCharacterSnapshot: SavedCharacter | null
  onUpdateCharacterYes: () => void
  onUpdateCharacterNo: () => void
}

export default function OrderConfirmation({
  service,
  region,
  orderNumber,
  verificationCode,
  codeCopied,
  onCodeCopy,
  orderDetails,
  discountAmount,
  formatGold,
  onClose,
  showUpdatePrompt,
  onUpdateCharacterYes,
  onUpdateCharacterNo,
}: OrderConfirmationProps) {
  const paidWithBalance = isPaidWithBalance(orderDetails)
  // A sale can take the whole price off
  const costsNothing = !paidWithBalance && orderDetails.total_gold === 0
  const navigate = useNavigate()
  const updatePromptYesRef = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    if (showUpdatePrompt && updatePromptYesRef.current) {
      updatePromptYesRef.current.focus()
    }
  }, [showUpdatePrompt])

  return (
    <div className="text-center">
      <div className="text-5xl sm:text-6xl mb-4">✅</div>
      <h2 id="order-modal-title" className="text-xl sm:text-2xl font-bold mb-2">Order Created!</h2>
      <p className="text-sm sm:text-base text-gray-400 mb-4">
        Your order number is:
      </p>
      <div className="bg-wow-accent text-wow-gold text-xl sm:text-2xl font-bold py-3 px-4 sm:px-6 rounded mb-4">
        {orderNumber}
      </div>

      {/* Verification Code Display */}
      {verificationCode && !paidWithBalance && !costsNothing && (
        <div className="bg-gray-800 rounded p-3 sm:p-4 mb-6" aria-label="Payment verification code">
          <p className="text-xs text-gray-400 mb-2">Payment Verification Code:</p>
          <div className="flex items-center justify-center gap-2">
            <span className="font-mono text-wow-gold text-lg tracking-wider">
              {verificationCode}
            </span>
            <button
              onClick={onCodeCopy}
              className="p-1.5 rounded hover:bg-wow-bg/50 transition-colors min-w-[44px] min-h-[44px] flex items-center justify-center"
              aria-label="Copy verification code"
              title={codeCopied ? 'Copied!' : 'Copy to clipboard'}
            >
              {codeCopied ? (
                <svg className="w-5 h-5 text-green-400" fill="none" viewBox="0 0 24 24" stroke="currentColor" aria-hidden="true">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 13l4 4L19 7" />
                </svg>
              ) : (
                <svg className="w-5 h-5 text-gray-400" fill="none" viewBox="0 0 24 24" stroke="currentColor" aria-hidden="true">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M8 16H6a2 2 0 01-2-2V6a2 2 0 012-2h8a2 2 0 012 2v2m-6 12h8a2 2 0 002-2v-8a2 2 0 00-2-2h-8a2 2 0 00-2 2v8a2 2 0 002 2z" />
                </svg>
              )}
            </button>
          </div>
          <span className="sr-only" aria-live="polite">
            {codeCopied ? 'Copied to clipboard' : ''}
          </span>
        </div>
      )}

      {/* Character Details Summary */}
      <div className="text-left bg-gray-800 rounded p-3 sm:p-4 mb-4">
        <h3 className="font-bold mb-2 text-sm sm:text-base">Order Summary</h3>
        <dl className="space-y-1 text-sm">
          <div className="flex justify-between">
            <dt className="text-gray-400">Service:</dt>
            <dd className="text-white">{service.name}</dd>
          </div>
          <div className="flex justify-between">
            <dt className="text-gray-400">Character:</dt>
            <dd className="text-white">{orderDetails.character_name}</dd>
          </div>
          <div className="flex justify-between">
            <dt className="text-gray-400">Realm:</dt>
            <dd className="text-white">{orderDetails.character_realm}</dd>
          </div>
          <div className="flex justify-between">
            <dt className="text-gray-400">Faction:</dt>
            <dd className={orderDetails.faction === 'alliance' ? 'text-blue-400' : 'text-red-400'}>
              {orderDetails.faction === 'alliance' ? 'Alliance' : 'Horde'}
            </dd>
          </div>
          <div className="flex justify-between">
            <dt className="text-gray-400">Region:</dt>
            <dd className="text-white">{region.toUpperCase()}</dd>
          </div>
          {(orderDetails.required_boosters ?? 1) > 1 && (
            <div className="flex justify-between">
              <dt className="text-gray-400">Team:</dt>
              <dd className="text-white">{orderDetails.required_boosters} boosters, one price for all</dd>
            </div>
          )}
          <div className="flex justify-between font-bold mt-2 pt-2 border-t border-gray-700">
            <dt className="text-gray-400">Total Gold:</dt>
            <dd className="text-wow-gold">{orderPrice(orderDetails)}</dd>
          </div>
          <div className="flex justify-between">
            <dt className="text-gray-400">Status:</dt>
            {/* For a customer it would say Pending Payment */}
            <dd><StatusBadge status={paidWithBalance ? 'confirmed' : 'pending'} audience={costsNothing ? 'staff' : 'customer'} /></dd>
          </div>
        </dl>
      </div>

      {/* Payment Instructions */}
      {paidWithBalance ? (
        <p className="text-left bg-green-500/10 border border-green-500/50 rounded p-3 sm:p-4 mb-6 text-sm sm:text-base text-green-400">
          Your balance covers this order, so there is no gold to send. It is confirmed and goes to our boosters now.
        </p>
      ) : costsNothing ? (
        // The words of its ticket in Discord (_payment_embed in bot/cogs/orders.py)
        <div className="text-left bg-gray-800 rounded p-3 sm:p-4 mb-6">
          <h3 className="font-bold mb-2 text-sm sm:text-base">What Happens Next</h3>
          <p className="text-gray-300 text-sm sm:text-base">
            The total is 0g: there is no gold to trade now. An admin will review your order.
          </p>
        </div>
      ) : (
        <div className="text-left bg-gray-800 rounded p-3 sm:p-4 mb-6">
          <h3 className="font-bold mb-2 text-sm sm:text-base">How to Pay:</h3>
          <ol className="list-decimal list-inside text-gray-300 space-y-2 text-sm sm:text-base">
            <li>Open World of Warcraft and log into your character</li>
            <TradeStep gold={orderDetails.total_gold} payTo={orderDetails.pay_to} />
            <li>Whisper your verification code <span className="font-mono text-wow-gold">{verificationCode}</span> during the trade</li>
            <li>Return here and mark your payment as submitted on the <a href={`/lookup?order=${orderNumber}`} className="text-blue-400 hover:underline">Order Lookup</a> page</li>
            <li>An admin will verify and confirm your payment. A screenshot is optional</li>
          </ol>
          {(discountAmount > 0 || orderDetails.loyalty_discount_display) && (
            <div className="mt-3 pt-3 border-t border-gray-700 text-green-400 text-sm space-y-1">
              {discountAmount > 0 && (
                <div>Affiliate balance discount applied: -{formatGold(discountAmount)}</div>
              )}
              {orderDetails.loyalty_discount_display && (
                <div>Loyalty discount: {orderDetails.loyalty_discount_display}</div>
              )}
            </div>
          )}
          <div className="mt-3 pt-3 border-t border-gray-700">
            <PaymentDeadline dueAt={orderDetails.payment_due_at} payTo={orderDetails.pay_to} />
            <div className="flex justify-between text-sm">
              <span className="text-gray-400">Amount Due:</span>
              <span className="text-wow-gold font-bold">{formatGold(orderDetails.total_gold)}</span>
            </div>
          </div>
        </div>
      )}

      {/* Update Saved Character Prompt (AC #4) */}
      {showUpdatePrompt && (
        <div
          className="bg-wow-accent border border-wow-gold/30 rounded-lg p-4 mb-4"
          role="alertdialog"
          aria-label="Update saved character"
          onKeyDown={(e) => {
            if (e.key === 'Tab') {
              const focusable = e.currentTarget.querySelectorAll<HTMLElement>('button')
              if (focusable.length === 0) return
              const first = focusable[0]
              const last = focusable[focusable.length - 1]
              if (e.shiftKey && document.activeElement === first) {
                e.preventDefault()
                last.focus()
              } else if (!e.shiftKey && document.activeElement === last) {
                e.preventDefault()
                first.focus()
              }
            }
          }}
        >
          <p className="text-sm font-medium mb-3">
            You modified your saved character. Update the saved profile with the new values?
          </p>
          <div className="flex gap-3">
            <button
              ref={updatePromptYesRef}
              onClick={onUpdateCharacterYes}
              className="btn-primary flex-1 min-h-[44px] text-sm"
              aria-label="Yes, update saved character"
            >
              Yes, Update
            </button>
            <button
              onClick={onUpdateCharacterNo}
              className="btn-secondary flex-1 min-h-[44px] text-sm"
              aria-label="No, keep original saved character"
            >
              No, Keep Original
            </button>
          </div>
        </div>
      )}

      <div className="flex flex-col sm:flex-row gap-3">
        <button
          onClick={() => navigate('/dashboard?tab=orders')}
          className="btn-primary flex-1 min-h-[44px]"
        >
          View My Orders
        </button>
        <button onClick={onClose} className="btn-secondary flex-1 min-h-[44px]">
          Close
        </button>
      </div>
    </div>
  )
}

export type { OrderDetails }
