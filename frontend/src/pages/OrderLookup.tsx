import { CustomerStatusBadge } from '../components/ui/StatusBadge'
import { COSTS_NOTHING, formatGold, isPaidWithBalance, orderPrice } from '../utils/format'
import { formatLocalTime } from '../utils/orderTime'
import { isBundleOrder } from '../utils/bundle'
import { apiReason } from '../utils/apiError'
import { useState, useEffect } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useSearchParams } from 'react-router'
import { toast } from 'sonner'
import { ordersApi, customerApi, Order, OrderTransitionHistory } from '../services/api'
import GroupComposition from '../components/GroupComposition'
import OrderProgressTracker from '../components/OrderProgressTracker'
import OrderTimeline from '../components/OrderTimeline'
import PaymentDeadline from '../components/PaymentDeadline'
import LiveTracker from '../components/LiveTracker'
import ScreenshotGallery from '../components/ScreenshotGallery'
import FeedbackSurvey from '../components/FeedbackSurvey'
import SaveAsFavorite from '../components/SaveAsFavorite'
import TradeStep from '../components/TradeStep'
import { useAuth } from '../context/AuthContext'
import OrderRefund from '../components/OrderRefund'
import { useWsStatus } from '../context/WebSocketContext'
import { nameOfKey } from '../utils/wow-constants'
import { SEO } from '../components/SEO'

function OrderLookup() {
  const { isAuthenticated, user } = useAuth()
  const { isConnected } = useWsStatus()
  const [searchParams] = useSearchParams()
  const [orderNumber, setOrderNumber] = useState('')
  const [order, setOrder] = useState<Order | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [codeCopied, setCodeCopied] = useState(false)
  const [showPaymentConfirm, setShowPaymentConfirm] = useState(false)
  const [paymentError, setPaymentError] = useState<string | null>(null)
  const [showCancelConfirm, setShowCancelConfirm] = useState(false)
  const queryClient = useQueryClient()

  // Until it ends, with its refund, a live message or a connection that comes back reads the order again (useWebSocket.ts).
  const isOpen = !!order && !['completed', 'cancelled'].includes(order.status)
  // Gold can arrive for an order that was cancelled already, also after another refund, and then it is given back.
  const isCancelled = order?.status === 'cancelled'
  const waitsForRefund = isCancelled && !!order.refund && order.refund.status !== 'refunded'
  // Team changes and refund receipts may arrive from Discord while the lookup is open. An unpaid
  // order can be cancelled at its deadline: the page must not go on asking for gold.
  const asksByItself = waitsForRefund || (isOpen && (order.required_boosters > 1 || order.status === 'pending'))
  const { data: refreshed } = useQuery({
    queryKey: ['order-lookup', order?.id, user?.id],
    queryFn: async () => (await ordersApi.lookup(order!.order_number)).data as Order,
    enabled: isAuthenticated && (isOpen || isCancelled),
    refetchInterval: asksByItself ? 15000 : false,
  })
  useEffect(() => {
    if (refreshed) setOrder(current => current?.id === refreshed.id ? refreshed : current)
  }, [refreshed])
  // A refresh that was on its way when the customer paid, cancelled or confirmed a refund would show the order as it was.
  const dropEarlierRead = () => queryClient.cancelQueries({ queryKey: ['order-lookup'] })

  const submitPaymentMutation = useMutation({
    mutationFn: (orderId: string) => ordersApi.submitPayment(orderId),
    onSuccess: (response) => {
      dropEarlierRead()
      setOrder(response.data)
      setShowPaymentConfirm(false)
      setPaymentError(null)
      queryClient.invalidateQueries({ queryKey: ['orders'] })
    },
    onError: (err: any) => {
      if (err.response?.status === 409) {
        setPaymentError('Payment has already been marked as submitted.')
      } else if (err.response?.status === 400) {
        setPaymentError(apiReason(err, 'Order is not in a valid state for payment submission.'))
      } else {
        setPaymentError(apiReason(err, 'Failed to submit payment. Please try again.'))
      }
    },
  })

  const cancelOrderMutation = useMutation({
    mutationFn: (orderId: string) => ordersApi.cancel(orderId),
    onSuccess: (response) => {
      dropEarlierRead()
      setOrder(response.data)
      setShowCancelConfirm(false)
      queryClient.invalidateQueries({ queryKey: ['orders'] })
      toast.success('Order cancelled successfully')
    },
    onError: (err) => toast.error(apiReason(err, 'Failed to cancel order')),
  })

  // Check if order already has a review
  const { data: hasReviewData, refetch: refetchHasReview, isFetched: hasReviewFetched } = useQuery({
    queryKey: ['hasReview', order?.id],
    queryFn: () => customerApi.checkHasReview(order!.id),
    enabled: !!order && order.status === 'completed' && isAuthenticated,
  })

  const hasReview = hasReviewData?.data?.has_review ?? false

  // With the status: a change that the page finds out by itself, without a live message, has a new line in the history.
  // The lines of before stay while it is read.
  const { data: historyData } = useQuery({
    queryKey: ['order-history', order?.id, order?.status],
    queryFn: () => ordersApi.getHistory(order!.id),
    enabled: !!order && isAuthenticated,
    placeholderData: (before, query) => (query?.queryKey[1] === order?.id ? before : undefined),
  })
  const transitionHistory: OrderTransitionHistory[] = historyData?.data || []

  const lookupOrder = useMutation({
    mutationFn: (num: string) => ordersApi.lookup(num),
    onSuccess: (response) => {
      setOrder(response.data)
      setError(null)
      setShowPaymentConfirm(false)
      setPaymentError(null)
      setShowCancelConfirm(false)
    },
    onError: (err: any) => {
      if (err.response?.status === 403) {
        setError('You can only view your own orders.')
      } else if (err.response?.status === 401) {
        setError('Please log in to view orders.')
      } else {
        setError('Order not found. Please check the order number.')
      }
      setOrder(null)
      setShowPaymentConfirm(false)
      setPaymentError(null)
      setShowCancelConfirm(false)
    },
  })

  // Auto-load order from URL query parameter
  const { mutate: doLookup } = lookupOrder
  useEffect(() => {
    const orderFromUrl = searchParams.get('order')
    if (orderFromUrl && isAuthenticated && !order) {
      setOrderNumber(orderFromUrl.toUpperCase())
      doLookup(orderFromUrl)
    }
  }, [searchParams, isAuthenticated, doLookup])

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    if (orderNumber.trim()) {
      lookupOrder.mutate(orderNumber.trim())
    }
  }

  // A custom order waits for its price, and one that a balance or a sale covers has nothing to send
  const hasPayment = (order: Order) => order.total_gold > 0

  return (
    <>
      <SEO
        title="Order Lookup | Track Your WoW Boost Status"
        description="Track your World of Warcraft boost order status in real-time. Enter your order number to see progress, completion status, and communicate with your booster."
        keywords="WoW order tracking, boost status, order lookup, track WoW boost, boost progress, order status check"
      />
      <div className="py-8 sm:py-12">
        <div className="container mx-auto px-4 max-w-2xl">
          <div className="text-center mb-8 sm:mb-12">
            <h1 className="text-2xl sm:text-4xl font-bold mb-3 sm:mb-4">Order Lookup</h1>
          <p className="text-sm sm:text-base text-gray-400">
            Enter your order number to check the status of your boost.
          </p>
        </div>

        {/* Login Required Message */}
        {!isAuthenticated && (
          <div className="bg-yellow-500/20 border border-yellow-500 rounded-lg p-3 sm:p-4 text-yellow-400 text-center text-sm sm:text-base mb-6 sm:mb-8">
            Please log in with Discord to look up your orders.
          </div>
        )}

        {/* Search Form */}
        <form onSubmit={handleSubmit} className="card mb-6 sm:mb-8">
          <div className="flex flex-col sm:flex-row gap-3 sm:gap-4">
            <input
              type="text"
              value={orderNumber}
              onChange={(e) => setOrderNumber(e.target.value.toUpperCase())}
              placeholder="Enter order number (e.g., WOW-0001)"
              className="input flex-1"
              disabled={!isAuthenticated}
            />
            <button
              type="submit"
              disabled={lookupOrder.isPending || !isAuthenticated}
              className="btn-primary px-6 sm:px-8 py-2"
            >
              {lookupOrder.isPending ? 'Searching...' : 'Search'}
            </button>
          </div>
        </form>

        {/* Error Message */}
        {error && (
          <div className="bg-red-500/20 border border-red-500 rounded-lg p-3 sm:p-4 text-red-400 text-center text-sm sm:text-base mb-6 sm:mb-8">
            {error}
          </div>
        )}

        {/* Order Details */}
        {order && (
          <div className="card p-4 sm:p-6">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4 sm:mb-6">
              <div className="flex items-center gap-4">
                <h2 className="text-xl sm:text-2xl font-bold">{order.order_number}</h2>
                {/* Not a bundle: a favorite is one service, and it would be charged at its own price. */}
                {order.service_id && !isBundleOrder(order) && (
                  <SaveAsFavorite
                    serviceId={order.service_id}
                    serviceName={order.order_number}
                    characterName={order.character_name}
                    characterRealm={order.character_realm}
                    characterClass={order.character_class || undefined}
                    faction={order.faction}
                    region={order.region}
                    selectedOptions={order.selected_options || undefined}
                  />
                )}
              </div>
              <CustomerStatusBadge order={order} size="md" />
            </div>

            {/* Progress Tracker */}
            <div className="mb-6 sm:mb-8">
              <OrderProgressTracker order={order} history={transitionHistory} />
            </div>

            {/* Order Info */}
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4 sm:gap-6">
              <div>
                <h3 className="text-base sm:text-lg font-bold mb-3 sm:mb-4">Order Details</h3>
                <dl className="space-y-2">
                  {order.verification_code && (
                    <div className="flex justify-between items-center" aria-label="Payment verification code">
                      <dt className="text-gray-400">Verification Code</dt>
                      <dd className="flex items-center gap-1.5">
                        <span className="font-mono text-wow-gold tracking-wider">{order.verification_code}</span>
                        <button
                          onClick={async () => {
                            try {
                              await navigator.clipboard.writeText(order.verification_code)
                              setCodeCopied(true)
                              setTimeout(() => setCodeCopied(false), 2000)
                            } catch {
                              // Clipboard API unavailable — user can still manually select the code
                            }
                          }}
                          className="p-1 rounded hover:bg-wow-bg/50 transition-colors min-w-[44px] min-h-[44px] flex items-center justify-center"
                          aria-label="Copy verification code"
                          title={codeCopied ? 'Copied!' : 'Copy to clipboard'}
                        >
                          {codeCopied ? (
                            <svg className="w-4 h-4 text-green-400" fill="none" viewBox="0 0 24 24" stroke="currentColor" aria-hidden="true">
                              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 13l4 4L19 7" />
                            </svg>
                          ) : (
                            <svg className="w-4 h-4 text-gray-400" fill="none" viewBox="0 0 24 24" stroke="currentColor" aria-hidden="true">
                              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M8 16H6a2 2 0 01-2-2V6a2 2 0 012-2h8a2 2 0 012 2v2m-6 12h8a2 2 0 002-2v-8a2 2 0 00-2-2h-8a2 2 0 00-2 2v8a2 2 0 002 2z" />
                            </svg>
                          )}
                        </button>
                        <span className="sr-only" aria-live="polite">
                          {codeCopied ? 'Copied to clipboard' : ''}
                        </span>
                      </dd>
                    </div>
                  )}
                  <div className="flex justify-between">
                    <dt className="text-gray-400">Total Price</dt>
                    <dd className={`font-bold ${order.needs_price ? 'text-purple-400' : 'text-wow-gold'}`}>
                      {orderPrice(order)}
                    </dd>
                  </div>
                  {order.loyalty_discount_display && (
                    <div className="flex justify-between">
                      <dt className="text-gray-400">Loyalty Discount</dt>
                      <dd className="text-green-400">{order.loyalty_discount_display}</dd>
                    </div>
                  )}
                  <div className="flex justify-between">
                    <dt className="text-gray-400">{order.refund ? 'Net Gold Paid' : 'Gold Paid'}</dt>
                    <dd className={order.gold_paid >= order.total_gold ? 'text-green-400' : 'text-yellow-400'}>
                      {formatGold(order.gold_paid)}
                    </dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-gray-400">Region</dt>
                    <dd>{order.region.toUpperCase()}</dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-gray-400">Created</dt>
                    <dd>{formatLocalTime(order.created_at)}</dd>
                  </div>
                  {order.completed_at && (
                    <div className="flex justify-between">
                      <dt className="text-gray-400">Completed</dt>
                      <dd>{formatLocalTime(order.completed_at)}</dd>
                    </div>
                  )}
                </dl>
              </div>

              <div>
                <h3 className="text-base sm:text-lg font-bold mb-3 sm:mb-4">Character</h3>
                <dl className="space-y-2 text-sm sm:text-base">
                  <div className="flex justify-between">
                    <dt className="text-gray-400">Name</dt>
                    <dd>{order.character_name}</dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-gray-400">Realm</dt>
                    <dd>{order.character_realm}</dd>
                  </div>
                  {order.character_class && (
                    <div className="flex justify-between">
                      <dt className="text-gray-400">Class</dt>
                      <dd>{nameOfKey(order.character_class)}</dd>
                    </div>
                  )}
                  <div className="flex justify-between">
                    <dt className="text-gray-400">Faction</dt>
                    <dd
                      className={
                        order.faction === 'alliance'
                          ? 'text-blue-400'
                          : 'text-red-400'
                      }
                    >
                      {order.faction.charAt(0).toUpperCase() + order.faction.slice(1)}
                    </dd>
                  </div>
                </dl>
              </div>
            </div>

            {/* The team, or the booster */}
            <div className="mt-6 pt-6 border-t border-gray-700">
              {order.required_boosters > 1 && order.filled_slots != null ? (
                <section aria-label="Team" aria-live="polite">
                  <div className="flex items-center justify-between gap-2">
                    <h3 className="font-bold">Team</h3>
                    <span className="text-wow-gold">{order.filled_slots}/{order.required_boosters} boosters</span>
                  </div>
                  <progress className="mt-2 w-full accent-yellow-400" max={order.required_boosters}
                    value={order.filled_slots} aria-label="Confirmed boosters" />
                  {order.status === 'rolling' && <p>Finding a team leader</p>}
                  {order.status === 'confirmed' && order.assembly_status === 'assembling' && <p>The leader is recruiting the team.</p>}
                  {order.status === 'confirmed' && order.assembly_status === 'ready' && <p>Team ready to start</p>}
                </section>
              ) : (
                <GroupComposition
                  orderBoosters={order.order_boosters || []}
                  requiredBoosters={order.required_boosters || 1}
                  assemblyStatus={order.assembly_status}
                  fallbackBoosterName={order.booster_id ? 'Assigned Booster' : null}
                  showPayouts={false}
                />
              )}
            </div>

            {order.notes && (
              <div className="mt-6 pt-6 border-t border-gray-700">
                <h3 className="text-lg font-bold mb-2">Notes</h3>
                <p className="text-gray-400">{order.notes}</p>
              </div>
            )}

            {/* Status-specific messages */}
            <div className="mt-6 pt-6 border-t border-gray-700">
              {order.status === 'pending' && order.needs_price && (
                <div className="bg-purple-500/10 border border-purple-500/50 rounded p-4">
                  <p className="text-purple-400">
                    <strong>Custom Order - Awaiting Quote:</strong> An admin will review your request{' '}
                    {order.discord_channel_id
                      ? 'and provide a price quote in your Discord ticket. Please check your ticket channel.'
                      : 'and write to you in Discord with its price.'}
                  </p>
                </div>
              )}
              {order.status === 'pending' && !order.needs_price && !hasPayment(order) && (
                <div className="bg-green-500/10 border border-green-500/50 rounded p-4">
                  <p className="text-green-400">
                    {isPaidWithBalance(order)
                      ? <><strong>Paid with balance:</strong> Your balance covers this order, so there is no gold to send. An admin will review it soon.</>
                      : <><strong>Nothing to pay:</strong> {COSTS_NOTHING}</>}
                  </p>
                </div>
              )}
              {order.status === 'pending' && hasPayment(order) && !order.payment_submitted_at && order.payment_rejection_reason && (
                <div className="bg-red-500/10 border border-red-500/50 rounded p-4 mb-4" role="alert">
                  <h4 className="text-red-400 font-bold mb-2">Payment Rejected</h4>
                  <p className="text-gray-300 text-sm">
                    Your payment was not verified. Reason: <span className="text-red-300 font-medium">{order.payment_rejection_reason}</span>
                  </p>
                  <p className="text-gray-400 text-sm mt-2">
                    Please resolve the issue and resubmit your payment below.
                  </p>
                </div>
              )}
              {/* The API gives the code to whoever pays, and to the admins. The others are not told how to pay */}
              {order.status === 'pending' && hasPayment(order) && !order.payment_submitted_at && !order.verification_code && (
                <div className="bg-yellow-500/10 border border-yellow-500/50 rounded p-4">
                  <p className="text-yellow-400">This order waits for the payment of its customer.</p>
                </div>
              )}
              {order.status === 'pending' && hasPayment(order) && !order.payment_submitted_at && order.verification_code && (
                <div className="bg-yellow-500/10 border border-yellow-500/50 rounded p-4">
                  <h4 className="text-yellow-400 font-bold mb-3">How to Pay:</h4>
                  <ol className="list-decimal list-inside text-gray-300 space-y-2 text-sm">
                    <li>Open World of Warcraft and log into your character</li>
                    <TradeStep gold={order.total_gold - order.gold_paid} payTo={order.pay_to} hasTicket={!!order.discord_channel_id} />
                    <li>Whisper your verification code <span className="font-mono text-wow-gold">{order.verification_code}</span> during the trade</li>
                    <li>Return here and click the button below to notify us. A screenshot is optional</li>
                  </ol>
                  <div className="mt-4 pt-3 border-t border-yellow-500/30">
                    {/* A partly paid order is never cancelled for this */}
                    {order.gold_paid === 0 && <PaymentDeadline dueAt={order.payment_due_at} payTo={order.pay_to} />}
                    <div className="flex justify-between text-sm mb-3">
                      <span className="text-gray-400">Amount Due:</span>
                      <span className="text-wow-gold font-bold">{formatGold(order.total_gold - order.gold_paid)}</span>
                    </div>
                    {paymentError && (
                      <div className="bg-red-500/20 border border-red-500/50 rounded p-2 mb-3 text-red-400 text-sm" role="alert">
                        {paymentError}
                      </div>
                    )}
                    {!showPaymentConfirm ? (
                      <button
                        onClick={() => setShowPaymentConfirm(true)}
                        className="w-full bg-wow-gold hover:bg-wow-gold/80 text-black font-bold py-3 px-4 rounded transition-colors min-h-[44px]"
                        aria-label="Mark payment as submitted"
                      >
                        Mark Payment Submitted
                      </button>
                    ) : (
                      <div
                        className="bg-yellow-500/10 border border-yellow-500/50 rounded p-4"
                        role="alertdialog"
                        aria-describedby="payment-confirm-text"
                      >
                        <p id="payment-confirm-text" className="text-yellow-300 text-sm mb-3">
                          Are you sure you've completed the gold trade in-game? This will notify our admins to verify your payment.
                        </p>
                        <div className="flex gap-3">
                          <button
                            onClick={() => submitPaymentMutation.mutate(order.id)}
                            disabled={submitPaymentMutation.isPending}
                            className="flex-1 bg-wow-gold hover:bg-wow-gold/80 text-black font-bold py-2 px-4 rounded transition-colors disabled:opacity-50 min-h-[44px]"
                          >
                            {submitPaymentMutation.isPending ? 'Submitting...' : "Yes, I've Paid"}
                          </button>
                          <button
                            onClick={() => {
                              setShowPaymentConfirm(false)
                              setPaymentError(null)
                            }}
                            className="flex-1 bg-gray-600 hover:bg-gray-700 text-white font-medium py-2 px-4 rounded transition-colors min-h-[44px]"
                          >
                            Cancel
                          </button>
                        </div>
                      </div>
                    )}
                  </div>
                </div>
              )}
              {order.status === 'pending' && hasPayment(order) && order.payment_submitted_at && (
                <div className="bg-blue-500/10 border border-blue-500/50 rounded p-4">
                  <p className="text-blue-400">
                    <strong>Payment Submitted</strong> — Awaiting admin confirmation.
                  </p>
                  <p className="text-gray-400 text-sm mt-2">
                    Submitted: <time dateTime={order.payment_submitted_at + 'Z'}>{formatLocalTime(order.payment_submitted_at)}</time>
                  </p>
                  <p className="text-gray-400 text-sm mt-1">
                    An admin will verify your gold trade and confirm the payment. You'll be notified when it's confirmed.
                  </p>
                  <span className="sr-only" aria-live="polite">Payment has been submitted and is awaiting admin confirmation</span>
                </div>
              )}
              {order.status === 'pending' && (
                <div className="mt-4">
                  {!showCancelConfirm ? (
                    <button
                      onClick={() => setShowCancelConfirm(true)}
                      className="w-full bg-red-500/20 hover:bg-red-500/30 text-red-400 border border-red-500/50 font-medium py-2 px-4 rounded transition-colors min-h-[44px]"
                      aria-label="Cancel this order"
                    >
                      Cancel Order
                    </button>
                  ) : (
                    <div
                      className="bg-red-500/10 border border-red-500/50 rounded p-4"
                      role="alertdialog"
                      aria-describedby="cancel-confirm-text"
                    >
                      <p id="cancel-confirm-text" className="text-red-300 text-sm mb-3">
                        Are you sure you want to cancel this order? This action cannot be undone.
                      </p>
                      <div className="flex gap-3">
                        <button
                          onClick={() => cancelOrderMutation.mutate(order.id)}
                          disabled={cancelOrderMutation.isPending}
                          className="flex-1 bg-red-500 hover:bg-red-600 text-white font-bold py-2 px-4 rounded transition-colors disabled:opacity-50 min-h-[44px]"
                        >
                          {cancelOrderMutation.isPending ? 'Cancelling...' : 'Yes, Cancel Order'}
                        </button>
                        <button
                          onClick={() => setShowCancelConfirm(false)}
                          className="flex-1 bg-gray-600 hover:bg-gray-700 text-white font-medium py-2 px-4 rounded transition-colors min-h-[44px]"
                        >
                          Keep Order
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              )}
              {order.status === 'confirmed' && (
                <div className="bg-green-500/10 border border-green-500/50 rounded p-4">
                  <p className="text-green-400">
                    <strong>Payment Confirmed!</strong> Your order is in queue and will
                    be assigned to a booster soon.
                  </p>
                </div>
              )}
              {order.status === 'in_progress' && (
                <div className="bg-blue-500/10 border border-blue-500/50 rounded p-4">
                  <p className="text-blue-400">
                    <strong>In Progress:</strong> A booster is currently working on your
                    order. You'll be notified when it's complete.
                  </p>
                </div>
              )}
              {order.status === 'completed' && (
                <div className="bg-wow-gold/10 border border-wow-gold/50 rounded p-4">
                  <p className="text-wow-gold">
                    <strong>Completed!</strong> Your boost has been completed. Thank you
                    for using our services!
                  </p>
                </div>
              )}
              {order.status === 'cancelled' && (
                <OrderRefund key={order.id} order={order} onConfirmed={user?.id === order.customer_id
                  ? refund => {
                    dropEarlierRead()
                    setOrder(current => current?.id === order.id ? { ...current, refund, gold_paid: 0 } : current)
                  }
                  : undefined} />
              )}
              {order.status === 'cancelled' && !order.refund && (
                <div className="bg-red-500/10 border border-red-500/50 rounded p-4">
                  <p className="text-red-400">
                    <strong>Order Cancelled</strong> — This order has been cancelled.
                  </p>
                </div>
              )}
            </div>
          </div>
        )}

        {/* Live Tracking for in-progress orders */}
        {order && order.status === 'in_progress' && (
          <div className="mt-8">
            <LiveTracker orderId={order.id} orderStatus={order.status} isWsConnected={isConnected} />
          </div>
        )}

        {/* Screenshot Gallery: also of an order that was cancelled, or that waits for another booster */}
        {order && order.status !== 'pending' && (
          <div className="mt-8">
            <ScreenshotGallery orderId={order.id} />
          </div>
        )}

        {/* Order Timeline for in-progress orders */}
        {order && (order.status === 'in_progress' || order.status === 'completed') && (
          <div className="mt-8">
            <OrderTimeline
              orderId={order.id}
              orderStatus={order.status}
              createdAt={order.created_at}
              completedAt={order.completed_at}
            />
          </div>
        )}

        {/* Feedback Survey for completed orders */}
        {order && order.status === 'completed' && (
          <div className="mt-8">
            <FeedbackSurvey
              orderId={order.id}
              orderStatus={order.status}
              boosters={order.required_boosters}
              hasReview={hasReview}
              hasReviewLoaded={hasReviewFetched}
              onReviewSubmitted={() => refetchHasReview()}
            />
          </div>
        )}
        </div>
      </div>
    </>
  )
}

export default OrderLookup
