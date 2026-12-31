import { CustomerStatusBadge } from '../components/ui/StatusBadge'
import { COSTS_NOTHING, formatGold, goldPaid, hasGoldToPay, isPaidWithBalance, orderPrice } from '../utils/format'
import { isCollected, isWhole, refreshHandOvers } from '../utils/handOver'
import { formatLocalTime } from '../utils/orderTime'
import { whatComesBack } from '../utils/comesBack'
import { isBundleOrder } from '../utils/bundle'
import { apiReason, isNotThere } from '../utils/apiError'
import { useState, useEffect, useRef, type ComponentProps } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Navigate, useLocation, useSearchParams } from 'react-router'
import { useLenis } from 'lenis/react'
import { toast } from 'sonner'
import { ordersApi, customerApi, Order, OrderTransitionHistory } from '../services/api'
import HandOver from '../components/HandOver'
import { Loading } from '../components/InfinityLoader'
import OrderLinks from '../components/OrderLinks'
import { AlreadyPaid, GoldWithAdvertiser, PaidToAdvertiser } from '../components/PaidToAdvertiser'
import FollowOrder from '../components/FollowOrder'
import { WhenCancelled } from '../components/OrderProgressTracker'
import PaymentDeadline from '../components/PaymentDeadline'
import SeatOfOrder from '../components/raids/SeatOfOrder'
import ScreenshotGallery from '../components/ScreenshotGallery'
import FeedbackSurvey from '../components/FeedbackSurvey'
import SaveAsFavorite from '../components/SaveAsFavorite'
import TradeStep from '../components/TradeStep'
import BackLink from '../components/ui/BackLink'
import Meter from '../components/ui/Meter'
import QueryError from '../components/ui/QueryError'
import { ROUTES } from '../constants/routes'
import { useAuth } from '../context/AuthContext'
import NotFound from './NotFound'
import OrderRefund from '../components/OrderRefund'
import { useWsStatus } from '../context/WebSocketContext'
import { nameOfKey } from '../utils/wow-constants'
import { SEO } from '../components/SEO'
import { canOpenPanel, pageName } from '../utils/panels'
import { ARE_YOU_SURE, SENT_THE_GOLD, soldAs, YES_SENT } from '../utils/status'
import type { User } from '../services/api/auth'

// As /my-status says it (bot/cogs/orders.py)
const NOBODY_YET = 'Not assigned yet'
const isTeam = (order: Order) => order.required_boosters > 1

/** Why there is nothing to see. Any other failure can pass: they can try again. */
const NOT_THEIRS: Record<number, string> = { 401: 'Sign in to see your orders.', 403: 'You can only view your own orders.' }

/** The list where this order is for whoever looks at it, with its name. Without an order it is the one of a customer. */
function listOf(order: Order | null, user: User | null): [string, string] {
  if (!order || order.customer_id === user?.id) return [ROUTES.dashboard, 'My Orders']
  const list = order.advertiser_id === user?.id ? ROUTES.advertiserOrders : canOpenPanel(user, ROUTES.admin) ? ROUTES.adminOrders : ROUTES.boosterOrders
  return [list, pageName(list)!]
}

/** What a button opens in its place, which needs more room than the button: all of it is on the screen. */
function Opened(box: ComponentProps<'div'>) {
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => { ref.current?.scrollIntoView({ block: 'nearest' }) }, [])
  return <div ref={ref} {...box} />
}

/** The page of an order. Its address says which one. */
function OrderLookup() {
  const { isAuthenticated, user } = useAuth()
  const { isConnected } = useWsStatus()
  const [searchParams] = useSearchParams()
  const { key: visit } = useLocation()
  const [order, setOrder] = useState<Order | null>(null)
  const [codeCopied, setCodeCopied] = useState(false)
  // Whom they say that they paid, while they are asked if they did
  const [confirming, setConfirming] = useState<'advertiser' | 'platform' | null>(null)
  const [paymentError, setPaymentError] = useState<string | null>(null)
  const [showCancelConfirm, setShowCancelConfirm] = useState(false)
  const queryClient = useQueryClient()

  // Until it ends, with its refund, a live message or a connection that comes back reads the order again (useWebSocket.ts).
  const isOpen = !!order && !['completed', 'cancelled'].includes(order.status)
  // Gold can arrive for an order that was cancelled already, also after another refund, and then it is given back.
  const isCancelled = order?.status === 'cancelled'
  // A seat of a raid run too, once it is closed: a part of it can go back, also later if a dispute decides it.
  const canGoBack = isCancelled || !!order?.seat && order.status === 'completed'
  const waitsForRefund = canGoBack && ((!!order.refund && order.refund.status !== 'refunded') || !!order.collected_by?.has)
  // Team changes and refund receipts may arrive from Discord while the lookup is open. An unpaid
  // order can be cancelled at its deadline: the page must not go on asking for gold. And without a live connection nothing else says how it goes.
  const asksByItself = waitsForRefund || (isOpen && (order.required_boosters > 1 || order.status === 'pending' || !isConnected))
  const { data: refreshed } = useQuery({
    queryKey: ['order-lookup', order?.id, user?.id],
    queryFn: async () => (await ordersApi.lookup(order!.order_number)).data as Order,
    enabled: isAuthenticated && (isOpen || canGoBack),
    refetchInterval: asksByItself ? 15000 : false,
  })
  useEffect(() => {
    if (refreshed) setOrder(current => current?.id === refreshed.id ? refreshed : current)
  }, [refreshed])
  // A refresh that was on its way when the customer paid, cancelled or confirmed a refund would show the order as it was.
  const dropEarlierRead = () => queryClient.cancelQueries({ queryKey: ['order-lookup'] })
  // The answer to what they do has no team, nor the code: those stay as they are until the order is read again.
  const showChanged = (changed: Order) => {
    dropEarlierRead()
    setOrder((current) => (current?.id === changed.id ? { ...current, ...changed } : current))
  }

  const submitPaymentMutation = useMutation({
    // The page can be older than the order: it says whom it told them to pay
    mutationFn: ({ orderId, toAdvertiser }: { orderId: string; toAdvertiser: boolean }) => ordersApi.submitPayment(orderId, toAdvertiser),
    onSuccess: (response) => {
      showChanged(response.data)
      setConfirming(null)
      setPaymentError(null)
      queryClient.invalidateQueries({ queryKey: ['orders'] })
      refreshHandOvers(queryClient)
    },
    onError: (err: any, { toAdvertiser }) => {
      if (toAdvertiser) {
        setPaymentError(apiReason(err, 'Failed to submit payment. Please try again.'))
      } else if (err.response?.status === 409) {
        // They said it already, or the sales of the run closed meanwhile: the page is older than the order
        setPaymentError(apiReason(err, 'You said it already. An admin is checking it.'))
        queryClient.invalidateQueries({ queryKey: ['order-lookup'] })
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
      showChanged(response.data)
      setShowCancelConfirm(false)
      queryClient.invalidateQueries({ queryKey: ['orders'] })
      toast.success('Order cancelled')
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
      setConfirming(null)
      setPaymentError(null)
      setShowCancelConfirm(false)
    },
    onError: () => {
      setOrder(null)
      setConfirming(null)
      setPaymentError(null)
      setShowCancelConfirm(false)
    },
  })

  // The address says which order this is. The bell changes it from here, and each visit reads it: also of the same number
  const { mutate: doLookup } = lookupOrder
  const orderFromUrl = searchParams.get('order')?.toUpperCase()
  useEffect(() => {
    if (orderFromUrl && isAuthenticated) doLookup(orderFromUrl)
  }, [visit, orderFromUrl, isAuthenticated, doLookup])
  const isOpening = isAuthenticated && !order && !lookupOrder.isError

  // An order starts at its top: whoever comes from the end of another page reads what to do now
  const title = useRef<HTMLHeadingElement>(null)
  const lenis = useLenis()
  useEffect(() => {
    if (!order?.id) return
    if (lenis) lenis.scrollTo(0, { immediate: true, force: true })
    else window.scrollTo(0, 0)
    title.current?.focus({ preventScroll: true })
  }, [order?.id]) // eslint-disable-line react-hooks/exhaustive-deps

  // Their advertiser collects the gold, or did. The customer says that they had paid them, also afterwards
  const who = order?.collected_by
  const isCustomer = !!order && user?.id === order.customer_id
  const alreadyPaid = who?.can_say_paid && isCustomer && order && (
    <AlreadyPaid
      who={who}
      isPending={submitPaymentMutation.isPending}
      isCancelled={isCancelled}
      error={submitPaymentMutation.variables?.toAdvertiser ? paymentError : null}
      onSay={() => submitPaymentMutation.mutate({ orderId: order.id, toAdvertiser: true })}
    />
  )

  // An admin can collect the order while the question is open. Then it closes: whom they paid is another question
  const receiver = order && isCollected(order) ? 'advertiser' : 'platform'
  const showPaymentConfirm = confirming === receiver
  const failedHere = !!submitPaymentMutation.variables?.toAdvertiser === (receiver === 'advertiser')

  // A custom order waits for its price, and one that a balance or a sale covers has nothing to send
  const hasPayment = (order: Order) => order.total_gold > 0
  // Nobody sends the gold of a seat while somebody else says that they paid for the last one, nor once its sales are closed
  const canPay = (order: Order) => !order.seat || order.seat.can_pay
  const isToPay = (order: Order) => order.status === 'pending' && hasPayment(order) && !order.payment_submitted_at
    && !!order.verification_code && canPay(order)

  /** Why the API did not take what they said. It stays when the order that is read then has nothing to pay any more. */
  const whyNotSaid = paymentError && failedHere && (
    <div className="bg-red-500/20 border border-red-500/50 rounded p-2 mb-3 text-red-400 text-sm" role="alert">
      {paymentError}
    </div>
  )
  /** The button that says that the gold was sent, and its question, in the words of Discord. */
  const sayItWasSent = (order: Order, label: string) => !showPaymentConfirm ? (
    <button
      onClick={() => setConfirming(receiver)}
      className="btn-primary w-full"
    >
      {label}
    </button>
  ) : (
    <Opened
      className="bg-yellow-500/10 border border-yellow-500/50 rounded p-4"
      role="alertdialog"
      aria-describedby="payment-confirm-text"
    >
      <p id="payment-confirm-text" className="text-yellow-300 text-sm mb-3">
        {ARE_YOU_SURE(order.order_number)}
      </p>
      <div className="flex gap-3">
        <button
          onClick={() => {
            setConfirming(null)
            setPaymentError(null)
          }}
          className="btn-secondary flex-1 px-3"
        >
          Not Yet
        </button>
        <button
          onClick={() => submitPaymentMutation.mutate({ orderId: order.id, toAdvertiser: confirming === 'advertiser' })}
          disabled={submitPaymentMutation.isPending}
          className="btn-primary flex-1 px-3"
        >
          {submitPaymentMutation.isPending ? 'Submitting...' : YES_SENT}
        </button>
      </div>
    </Opened>
  )

  /** What there is to do now about an order that is not confirmed yet, or whom it waits for. */
  const whatNow = order?.status === 'pending' && (
    <div className="mb-6 sm:mb-8 empty:hidden">
      {order.needs_price && (
        <div className="bg-purple-500/10 border border-purple-500/50 rounded p-4">
          <p className="text-purple-400">
            <strong>Custom Order - Awaiting Quote:</strong> An admin will review your request{' '}
            {order.discord_channel_id
              ? 'and provide a price quote in your Discord ticket. Please check your ticket channel.'
              : 'and write to you in Discord with its price.'}
          </p>
        </div>
      )}
      {!order.needs_price && !hasPayment(order) && (
        <div className="bg-green-500/10 border border-green-500/50 rounded p-4">
          <p className="text-green-400">
            {isPaidWithBalance(order)
              ? <><strong>Paid with balance:</strong> Your balance covers this order, so there is no gold to send. An admin will review it soon.</>
              : <><strong>Nothing to pay:</strong> {COSTS_NOTHING}</>}
          </p>
        </div>
      )}
      {hasPayment(order) && !order.payment_submitted_at && order.payment_rejection_reason && (
        <div className="bg-red-500/10 border border-red-500/50 rounded p-4 mb-4" role="alert">
          {/* In the words of its notice (order_notices.py) */}
          <h4 className="text-red-400 font-bold mb-2">Payment Not Confirmed</h4>
          <p className="text-gray-300 text-sm break-words">
            We could not confirm your payment: <span className="text-red-300 font-medium">{order.payment_rejection_reason}</span>
          </p>
          {canPay(order) && <p className="text-gray-300 text-sm mt-2">Send it and press {SENT_THE_GOLD} again.</p>}
        </div>
      )}
      {/* The API gives the code to whoever pays, and to the admins. The others are not told how to pay */}
      {hasPayment(order) && !order.payment_submitted_at && !order.verification_code && !order.hand_over && (
        <div className="bg-yellow-500/10 border border-yellow-500/50 rounded p-4">
          <p className="text-yellow-400">This order waits for the payment of its customer.</p>
        </div>
      )}
      {alreadyPaid}
      {/* They can have made the trade before they read that they had to wait. Without this, nobody would look for their gold */}
      {order.seat?.hold && isCustomer && (
        <div className="bg-yellow-500/10 border border-yellow-500/50 rounded p-4">
          <p className="text-gray-300 text-sm mb-3">If you had made the trade before you read this, say it: an admin looks for your gold.</p>
          {sayItWasSent(order, 'I had sent it already')}
        </div>
      )}
      {isToPay(order) && (
        <div className="bg-yellow-500/10 border border-yellow-500/50 rounded p-4">
          <h4 className="text-yellow-400 font-bold mb-3">How to Pay:</h4>
          <ol className="list-decimal list-inside text-gray-300 space-y-2 text-sm">
            <li>Open World of Warcraft and log into your character</li>
            <TradeStep
              gold={order.total_gold - order.gold_paid} payTo={order.pay_to} hasTicket={!!order.discord_channel_id}
              advertiser={isCollected(order) ? who?.name : undefined}
            />
            <li>Whisper your verification code <span className="font-mono text-wow-gold whitespace-nowrap">{order.verification_code}</span> during the trade</li>
            <li>Press <strong>{SENT_THE_GOLD}</strong> below. A screenshot is optional</li>
          </ol>
          {who && isCollected(order) && (
            <p className="text-gray-300 text-sm mt-3">
              Pay only this amount, and only to this character. {who.name} hands your gold to an admin, and your order starts then.
            </p>
          )}
          <div className="mt-4 pt-3 border-t border-yellow-500/30">
            {/* A partly paid order is never cancelled for this */}
            {order.gold_paid === 0 && <PaymentDeadline dueAt={order.payment_due_at} payTo={order.pay_to} />}
            <div className="flex justify-between text-sm mb-3">
              <span className="text-gray-400">Amount Due:</span>
              <span className="text-wow-gold font-bold">{formatGold(order.total_gold - order.gold_paid)}</span>
            </div>
            {whyNotSaid}
            {sayItWasSent(order, SENT_THE_GOLD)}
          </div>
        </div>
      )}
      {who && who.has > 0 && <PaidToAdvertiser who={who} />}
      {/* Whoever does the order, or booked it, made no trade */}
      {order.payment_submitted_at && !order.verification_code && !isCustomer && !order.hand_over && (
        <div className="bg-blue-500/10 border border-blue-500/50 rounded p-4">
          <p className="text-blue-400">This order starts when an admin has its gold.</p>
        </div>
      )}
      {hasPayment(order) && order.payment_submitted_at && (order.verification_code || isCustomer) && !who?.has && (
        <div className="bg-blue-500/10 border border-blue-500/50 rounded p-4">
          <p className="text-blue-400" role="status">
            {isCustomer ? 'You said that you sent the gold.' : 'The customer said that they sent the gold.'} An admin is checking it.
          </p>
          <p className="text-gray-400 text-sm mt-2">
            On <time dateTime={order.payment_submitted_at + 'Z'}>{formatLocalTime(order.payment_submitted_at)}</time>.
            {isCustomer && " You'll be notified when it is confirmed."}
          </p>
        </div>
      )}
    </div>
  )
  // It is the first thing. Only a seat says how it is before: they can have to wait with the gold
  const isFirst = !!order && (!order.seat || isToPay(order))
  /** The gold that comes back to its customer. Once an admin has sent it they have something to do, or they have it already, and then it is
   *  where what to do about a payment is. Before that it is under the rest. */
  const isRefundFirst = isCustomer && !!order.refund && order.refund.status !== 'pending'
  const itsRefund = order && canGoBack && (
    <OrderRefund key={order.id} order={order} onConfirmed={isCustomer
      ? refund => {
        dropEarlierRead()
        const left = isCancelled ? 0 : Math.max(0, order.gold_paid - (order.refund?.amount ?? 0))
        setOrder(current => current?.id === order.id
          ? { ...current, refund, gold_paid: left, given_back: (current.given_back ?? 0) + refund.amount } : current)
      }
      : undefined} />
  )

  if (!orderFromUrl) return <Navigate to={ROUTES.dashboard} replace />
  const [list, listName] = listOf(order, user)
  // By a dispute, or before the last refund. What a refund of a cancelled order or of a seat gave back is in its receipt
  const givenBack = (order?.given_back ?? 0) - (order?.refund?.status === 'refunded' ? order.refund.amount : 0)
  const status = (lookupOrder.error as { response?: { status?: number } } | null)?.response?.status ?? 0
  const isMissing = lookupOrder.isError && isNotThere(lookupOrder.error)

  return (
    <>
      {!isMissing && <SEO title={order?.order_number ?? 'Order'} description="An order: how to pay it, and how it goes." keywords="order" noIndex />}
      <div className="py-8 sm:py-12">
        <div className="container mx-auto px-4 max-w-2xl">
        {!isOpening && !isMissing && (
          <BackLink to={list}>{listName}</BackLink>
        )}
        {isOpening && <Loading>Loading order...</Loading>}

        {isMissing && (
          <NotFound what="Order" others={{ to: list, label: listName }}>There is no order {orderFromUrl}. Check its number.</NotFound>
        )}
        {lookupOrder.isError && !isMissing && (NOT_THEIRS[status] ? (
          <div role="alert" className="bg-red-500/20 border border-red-500 rounded-lg p-3 sm:p-4 text-red-400 text-center text-sm sm:text-base">
            {NOT_THEIRS[status]}
          </div>
        ) : <QueryError error={lookupOrder.error} what="this order" onRetry={() => doLookup(orderFromUrl)} />)}

        {/* Order Details */}
        {order && (
          <div className="card p-4 sm:p-6">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4 sm:mb-6">
              <div className="min-w-0">
                <div className="flex items-center gap-4">
                  <h1 ref={title} tabIndex={-1} className="text-xl sm:text-2xl font-bold outline-none">{order.order_number}</h1>
                  {/* Not a bundle: a favorite is one service, and it would be charged at its own price. Nor a seat, which is of one run. */}
                  {order.service_id && !order.seat && !isBundleOrder(order) && (
                    <SaveAsFavorite
                      key={order.id}
                      serviceId={order.service_id}
                      serviceName={soldAs(order)}
                      characterName={order.character_name}
                      characterRealm={order.character_realm}
                      characterClass={order.character_class || undefined}
                      faction={order.faction}
                      region={order.region}
                      selectedOptions={order.selected_options || undefined}
                    />
                  )}
                </div>
                {!order.seat && <p className="text-gray-300 mt-1 break-words">{soldAs(order)}</p>}
              </div>
              {/* This and the next one are read aloud when they change. Both are always there: what comes together with its text is not read */}
              <div aria-live="polite"><CustomerStatusBadge order={order} size="md" /></div>
            </div>
            <div aria-live="polite">{isCancelled && <WhenCancelled history={transitionHistory} isUnderBadge />}</div>

            {isFirst && whatNow}
            {isRefundFirst && <div className="mb-6 sm:mb-8 empty:hidden">{itsRefund}</div>}

            {/* How it goes. A seat has no stages of its own: its run is played on one night */}
            <div className="mb-6 sm:mb-8 empty:hidden">
              {order.seat ? (
                <>
                  <SeatOfOrder
                    key={order.id} order={order} seat={order.seat} isTheirs={isCustomer}
                    onChange={() => queryClient.invalidateQueries({ queryKey: ['order-lookup', order.id] })}
                  />
                  {!canPay(order) && whyNotSaid && <div className="mt-4">{whyNotSaid}</div>}
                </>
              ) : !isCancelled && <FollowOrder key={order.id} order={order} history={transitionHistory} isTheirs={isCustomer} />}
            </div>
            {!isFirst && whatNow}

            {/* Order Info */}
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4 sm:gap-6">
              <div>
                <h3 className="text-base sm:text-lg font-bold mb-3 sm:mb-4">Order Details</h3>
                <dl className="space-y-2">
                  {/* Nobody does an order that was cancelled. A team has its own part, and the boosters of a seat are the ones of its run */}
                  {!order.seat && !isTeam(order) && !isCancelled && (
                    <div className="flex justify-between gap-3">
                      <dt className="text-gray-400">Booster</dt>
                      <dd className="min-w-0 break-words text-right">{order.booster_names?.[0] ?? NOBODY_YET}</dd>
                    </div>
                  )}
                  {order.verification_code && hasGoldToPay(order) && (
                    <div className="flex justify-between items-center" aria-label="Payment verification code">
                      <dt className="text-gray-400">Verification Code</dt>
                      <dd className="flex items-center gap-1.5">
                        <span className="font-mono text-wow-gold tracking-wider whitespace-nowrap">{order.verification_code}</span>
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
                  {([['Affiliate balance', order.affiliate_balance_used], ['Milestone balance', order.loyalty_balance_used]] as const).map(([name, used]) => !!used && (
                    <div key={name} className="flex justify-between gap-3">
                      <dt className="text-gray-400">{name}</dt>
                      {/* The one of an affiliate pays first what they owe, so it can be in no account */}
                      {isCancelled
                        ? <dd className="text-right">{formatGold(used)}, {isCustomer && name === 'Milestone balance' ? 'back in your account' : 'given back'}</dd>
                        : <dd>-{formatGold(used)}</dd>}
                    </div>
                  ))}
                  {hasGoldToPay(order) && (
                    <div className="flex justify-between">
                      <dt className="text-gray-400">Gold Paid</dt>
                      <dd className="text-yellow-400">{goldPaid(order)}</dd>
                    </div>
                  )}
                  {givenBack > 0 && (
                    <div className="flex justify-between">
                      <dt className="text-gray-400">Given Back</dt>
                      <dd className="text-gray-300">{formatGold(givenBack)}</dd>
                    </div>
                  )}
                  <div className="flex justify-between">
                    <dt className="text-gray-400">Region</dt>
                    <dd>{order.region.toUpperCase()}</dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-gray-400">Created</dt>
                    <dd>{formatLocalTime(order.created_at)}</dd>
                  </div>
                  {order.scheduled_for && (
                    <div className="flex justify-between gap-3">
                      <dt className="text-gray-400">Requested Time</dt>
                      <dd className="text-right">{formatLocalTime(order.scheduled_for)}</dd>
                    </div>
                  )}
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
                  <div className="flex justify-between gap-3">
                    <dt className="text-gray-400">Name</dt>
                    <dd className="min-w-0 break-words text-right">{order.character_name}</dd>
                  </div>
                  <div className="flex justify-between gap-3">
                    <dt className="text-gray-400">Realm</dt>
                    <dd className="min-w-0 break-words text-right">{order.character_realm}</dd>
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

            {isTeam(order) && !isCancelled && (
              <section aria-label="Team" aria-live="polite" className="mt-6 pt-6 border-t border-gray-700">
                <div className="flex items-center justify-between gap-2">
                  <h3 className="font-bold">Team</h3>
                  <span className="text-wow-gold">{order.filled_slots ?? 0}/{order.required_boosters} boosters</span>
                </div>
                {/* Only while it is built: after that it says nothing more than the number */}
                {(order.status === 'rolling' || (order.status === 'confirmed' && order.assembly_status !== 'ready')) && (
                  <Meter label="Confirmed boosters" percent={((order.filled_slots ?? 0) / order.required_boosters) * 100} className="mt-2" />
                )}
                {order.booster_names?.length ? (
                  <ul className="my-2 flex flex-wrap gap-2">
                    {order.booster_names.map((name, place) => <li key={place} className="bg-gray-800/50 rounded-lg px-3 py-1 text-sm max-w-full break-words">{name}</li>)}
                  </ul>
                ) : <p>{NOBODY_YET}</p>}
                {order.status === 'rolling' && <p>Finding a team leader</p>}
                {order.status === 'confirmed' && order.assembly_status === 'assembling' && <p>The leader is recruiting the team.</p>}
                {order.status === 'confirmed' && order.assembly_status === 'ready' && <p>Team ready to start</p>}
              </section>
            )}

            {order.notes && (
              <div className="mt-6 pt-6 border-t border-gray-700">
                <h3 className="text-lg font-bold mb-2">Notes</h3>
                <p className="text-gray-400 break-words">{order.notes}</p>
              </div>
            )}

            {/* The gold that its advertiser has, or that goes back. How the order goes is above */}
            <div className="mt-6 pt-6 border-t border-gray-700 empty:hidden">
              {isWhole(order.hand_over) && user?.id === order.advertiser_id && (
                <HandOver key={order.id} order={order} gold={order.hand_over} onChange={(changed) => { dropEarlierRead(); setOrder(changed) }} />
              )}
              {!isRefundFirst && itsRefund}
              {order.status === 'cancelled' && who && who.has > 0 && <GoldWithAdvertiser who={who} />}
              {order.status === 'cancelled' && alreadyPaid}
              {order.status === 'cancelled' && who && !who.has && order.payment_rejection_reason && (
                <p className="mt-4 text-sm text-gray-300 break-words">
                  An admin closed it: {order.payment_rejection_reason}. If you paid and do not have your gold back, tell us with /ticket in Discord.
                </p>
              )}
            </div>

            {/* At the end, away from the button that says that the gold was sent */}
            {order.status === 'pending' && !order.seat && (
              <div className="mt-6">
                {!showCancelConfirm ? (
                  <button
                    onClick={() => setShowCancelConfirm(true)}
                    className="text-sm text-red-400 hover:text-red-300 hover:underline min-h-[44px]"
                    aria-label="Cancel this order"
                  >
                    Cancel Order
                  </button>
                ) : (
                  <Opened
                    className="bg-red-500/10 border border-red-500/50 rounded p-4"
                    role="alertdialog"
                    aria-describedby="cancel-confirm-text"
                  >
                    <p id="cancel-confirm-text" className="text-red-300 text-sm mb-3">
                      {`This order ends, and it cannot be opened again. ${isCustomer ? whatComesBack(order) : ''}`.trim()}
                    </p>
                    <div className="flex gap-3">
                      <button onClick={() => setShowCancelConfirm(false)} className="btn-secondary flex-1">Keep It</button>
                      <button
                        onClick={() => cancelOrderMutation.mutate(order.id)}
                        disabled={cancelOrderMutation.isPending}
                        className="btn-danger flex-1"
                      >
                        {cancelOrderMutation.isPending ? 'Cancelling...' : 'Yes, Cancel Order'}
                      </button>
                    </div>
                  </Opened>
                )}
              </div>
            )}
          </div>
        )}

        {/* Screenshot Gallery: also of an order that was cancelled, or that waits for another booster */}
        {order && order.status !== 'pending' && !order.seat && (
          <div className="mt-8">
            <ScreenshotGallery orderId={order.id} />
          </div>
        )}

        {/* The card to review an order that is done, once it is known if they did */}
        {order && order.status === 'completed' && hasReviewFetched && (!order.seat || order.seat.can_review) && (
          <div className="mt-8">
            <FeedbackSurvey
              key={order.id}
              orderId={order.id}
              orderStatus={order.status}
              boosters={order.seat ? 1 : order.required_boosters}
              hasReview={hasReview}
              onReviewSubmitted={() => refetchHasReview()}
            />
          </div>
        )}

        {/* The same as in its row of My Orders */}
        {isCustomer && (
          <div className="mt-6 flex flex-wrap gap-x-6 text-sm [&>*]:min-h-[44px] [&>*]:inline-flex [&>*]:items-center empty:hidden"><OrderLinks order={order} /></div>
        )}
        </div>
      </div>
    </>
  )
}

export default OrderLookup
