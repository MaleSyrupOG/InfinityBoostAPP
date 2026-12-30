import PageTitle from '../../../components/PageTitle'
import { counted, formatDateTime, formatGold } from '../../../utils/format'
import { useState, type ReactNode } from 'react'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useAsked } from '../../../hooks/useAsked'
import { everyPage } from '../../../utils/everyPage'
import { useAuth } from '../../../context/AuthContext'
import { hasRole } from '../../../services/api/auth'
import { adminApi } from '../../../services/api'
import { DataTable, type Column, SlidePanel } from '../../../components/admin/shared'
import OrderLink from '../../../components/admin/OrderLink'
import QueryError from '../../../components/ui/QueryError'
import ArrivedMail from '../../../components/addon/ArrivedMail'
import HandOverDecision, { type Deciding } from '../../../components/admin/HandOverDecision'
import { ANOTHER_ADMIN_WRITES } from '../../../utils/permissions'
interface Transaction {
  id: string
  order_id: string
  type: string
  gold_amount: number
  paid_by_discord_id: string | null
  paid_by_character: string | null
  paid_by_realm: string | null
  character_received: string
  realm_received: string
  payment_method: string | null
  confirmed_by_discord_id: string | null
  confirmed_by_discord_username: string | null
  confirmed_at: string | null
  notes: string | null
  created_at: string
  order_number: string | null
  service_name: string | null
  /** Whom a payout by hand pays, if its order names no booster. */
  booster_discord_username?: string | null
  /** It is of an order that its advertiser collects, and what is written down in it can still be taken off. */
  can_undo?: boolean
  /** The same, and the order is of whoever looks at it: another admin does it. */
  another_undoes?: boolean
}

interface TopCharacter {
  character: string
  realm: string
  total_gold: number
  transaction_count: number
}

const typeStyles: Record<string, string> = {
  payment: 'bg-green-500/20 text-green-400',
  refund: 'bg-red-500/20 text-red-400',
  payout: 'bg-blue-500/20 text-blue-400',
}

const columns: Column<Transaction>[] = [
  {
    key: 'created_at',
    header: 'Date',
    sortable: true,
    render: (row) => (
      <span className="text-gray-400 whitespace-nowrap">{formatDateTime(row.created_at)}</span>
    ),
    csvValue: (row) => row.created_at,
  },
  {
    key: 'order_number',
    header: 'Order',
    sortable: true,
    render: (row) => (
      row.order_number ? <OrderLink number={row.order_number} id={row.order_id} /> : <span>-</span>
    ),
  },
  {
    key: 'type',
    header: 'Type',
    sortable: true,
    render: (row) => (
      <span className={`px-2 py-1 rounded text-xs ${typeStyles[row.type] ?? 'bg-gray-500/20 text-gray-400'}`}>
        {row.type}
      </span>
    ),
  },
  {
    key: 'gold_amount',
    header: 'Amount',
    sortable: true,
    render: (row) => (
      <span className="text-wow-gold font-bold">{formatGold(row.gold_amount)}</span>
    ),
  },
  {
    key: 'character_received',
    header: 'Received By',
    render: (row) => (
      <span>{row.character_received}-{row.realm_received}</span>
    ),
    csvValue: (row) => `${row.character_received}-${row.realm_received}`,
  },
  {
    key: 'payment_method',
    header: 'Method',
    render: (row) => (
      <span className="text-gray-400">{row.payment_method ?? '-'}</span>
    ),
  },
  {
    key: 'confirmed_by_discord_username',
    header: 'Confirmed By',
    render: (row) => (
      <span className="text-gray-400">{row.confirmed_by_discord_username ?? '-'}</span>
    ),
  },
]

function StatsCardSkeleton() {
  return (
    <div className="grid grid-cols-2 md:grid-cols-4 gap-3 sm:gap-4">
      {Array.from({ length: 4 }).map((_, i) => (
        <div key={i} className="card p-4 sm:p-6">
          <div className="h-7 w-24 bg-wow-accent/50 animate-pulse rounded mb-2" />
          <div className="h-4 w-32 bg-wow-accent/30 animate-pulse rounded" />
        </div>
      ))}
    </div>
  )
}

export default function TransactionsTab() {
  const { user, isAuthenticated } = useAuth()
  const [selectedTransaction, setSelectedTransaction] = useState<Transaction | null>(null)
  const [deciding, setDeciding] = useState<Deciding | null>(null)

  const { asked, forApi, ask } = useAsked()

  const { data: transactionsData, isLoading: transactionsLoading, isLoadingError, error, refetch, isFetching, isPlaceholderData } = useQuery({
    queryKey: ['admin-transactions', forApi],
    queryFn: () => adminApi.listTransactions(forApi),
    enabled: isAuthenticated && hasRole(user, 'admin'),
    placeholderData: keepPreviousData,
  })

  const { data: transactionStatsData, isLoading: statsLoading } = useQuery({
    queryKey: ['admin-transaction-stats'],
    queryFn: () => adminApi.getTransactionStats(),
    enabled: isAuthenticated && hasRole(user, 'admin'),
  })

  const statsCards = [
    { label: 'Payments Received', value: transactionStatsData?.data?.total_payments_received ?? 0, color: 'text-green-400' },
    { label: 'Refunds', value: transactionStatsData?.data?.total_refunds ?? 0, color: 'text-red-400' },
    { label: 'Booster Payouts', value: transactionStatsData?.data?.total_payouts ?? 0, color: 'text-blue-400' },
    { label: 'Advertiser Payouts', value: transactionStatsData?.data?.total_advertiser_payouts ?? 0, color: 'text-purple-400' },
    { label: 'Net Gold', value: transactionStatsData?.data?.net_gold ?? 0, color: 'text-wow-gold' },
    { label: 'Pending Refunds', value: transactionStatsData?.data?.pending_refunds ?? 0, color: 'text-amber-300' },
    { label: 'Net after pending refunds', value: transactionStatsData?.data?.available_gold ?? 0, color: 'text-emerald-400' },
  ]

  return (
    <div className="space-y-4 sm:space-y-6">
      <PageTitle />

      {/* Transaction Stats */}
      {statsLoading ? (
        <StatsCardSkeleton />
      ) : transactionStatsData?.data ? (
        <div className="grid grid-cols-2 xl:grid-cols-4 gap-3 sm:gap-4">
          {statsCards.map((card) => (
            <div key={card.label} className="card p-3 sm:p-5">
              <div className={`text-base sm:text-2xl font-bold ${card.color}`}>
                {formatGold(card.value)}
              </div>
              <div className="text-gray-400 text-xs sm:text-sm">{card.label}</div>
            </div>
          ))}
        </div>
      ) : null}

      {/* Top Receiving Characters */}
      {(transactionStatsData?.data?.top_receiving_characters?.length ?? 0) > 0 && (
        <div className="card p-4 sm:p-6">
          <h3 className="text-base sm:text-lg font-bold mb-3">Top Receiving Characters</h3>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
            {transactionStatsData!.data.top_receiving_characters.map((char: TopCharacter, i: number) => (
              <div key={i} className="bg-wow-accent rounded p-3">
                <div className="font-bold">{char.character}-{char.realm}</div>
                <div className="text-wow-gold">{formatGold(char.total_gold)}</div>
                <div className="text-xs text-gray-400">{counted(char.transaction_count, 'transaction')}</div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Transactions DataTable */}
      <div className="card p-4 sm:p-6">
        <div className="mb-4"><ArrivedMail /></div>
        {isLoadingError ? (
          <QueryError error={error} onRetry={() => refetch()} what="the transactions" retrying={isFetching} />
        ) : (
          <DataTable
            columns={columns}
            data={transactionsData?.data?.transactions ?? []}
            isLoading={transactionsLoading}
            searchPlaceholder="Search by order number..."
            searchKeys={['order_number', 'type', 'confirmed_by_discord_username']}
            onRowClick={(row) => setSelectedTransaction(row)}
            emptyMessage={asked.search ? 'No transactions found' : 'No transactions recorded yet'}
            emptyDescription={asked.search ? 'Try adjusting your search' : 'Transactions will appear here once orders are processed'}
            exportFilename="transactions"
            pages={{
              asked, ask, total: transactionsData?.data?.total ?? 0, isOld: isPlaceholderData,
              every: () => everyPage<Transaction>(100, (page) => adminApi.listTransactions({ ...forApi, page, page_size: 100 }).then(({ data }) => ({ rows: data.transactions, total: data.total }))),
            }}
          />
        )}
      </div>

      {/* Transaction Detail Panel */}
      <SlidePanel
        isOpen={!!selectedTransaction}
        onClose={() => setSelectedTransaction(null)}
        title="Transaction Detail"
      >
        {selectedTransaction && (
          <>
            <TransactionDetail transaction={selectedTransaction} />
            {selectedTransaction.can_undo && selectedTransaction.order_number && (
              <button
                type="button"
                onClick={() => {
                  setDeciding({ what: 'undo', orderNumber: selectedTransaction.order_number!, customer: 'The customer', advertiser: 'its advertiser' })
                  setSelectedTransaction(null)
                }}
                className="mt-6 text-sm border border-orange-500 text-orange-400 hover:bg-orange-500/20 px-4 py-2 rounded font-medium transition-colors"
              >
                This Was a Mistake
              </button>
            )}
            {selectedTransaction.another_undoes && <p className="mt-6 text-sm text-gray-400">{ANOTHER_ADMIN_WRITES}</p>}
          </>
        )}
      </SlidePanel>
      <HandOverDecision deciding={deciding} onClose={() => setDeciding(null)} />
    </div>
  )
}

function TransactionDetail({ transaction }: { transaction: Transaction }) {
  const typeBadge = typeStyles[transaction.type] ?? 'bg-gray-500/20 text-gray-400'

  const fields: Array<{ label: string; value: ReactNode }> = [
    { label: 'Order Number', value: transaction.order_number && <OrderLink number={transaction.order_number} id={transaction.order_id} /> },
    { label: 'Date', value: formatDateTime(transaction.created_at) },
    { label: 'Character', value: transaction.character_received },
    { label: 'Realm', value: transaction.realm_received },
    ...(transaction.booster_discord_username ? [{ label: 'Booster', value: transaction.booster_discord_username }] : []),
    { label: 'Payment Method', value: transaction.payment_method },
    { label: 'Confirmed By', value: transaction.confirmed_by_discord_username },
    { label: 'Confirmed At', value: transaction.confirmed_at ? formatDateTime(transaction.confirmed_at) : null },
    { label: 'Paid By (Character)', value: transaction.paid_by_character },
    { label: 'Paid By (Realm)', value: transaction.paid_by_realm },
    { label: 'Service', value: transaction.service_name },
    { label: 'Notes', value: transaction.notes },
  ]

  return (
    <div className="space-y-4">
      {/* Type badge + amount header */}
      <div className="flex items-center justify-between">
        <span className={`px-3 py-1 rounded text-sm font-medium ${typeBadge}`}>
          {transaction.type}
        </span>
        <span className="text-wow-gold font-bold text-lg">
          {formatGold(transaction.gold_amount)}
        </span>
      </div>

      {/* Detail fields */}
      <div className="space-y-3">
        {fields.map(({ label, value }) => (
          <div key={label} className="flex justify-between items-start gap-4">
            <span className="text-gray-400 text-sm shrink-0">{label}</span>
            <span className="text-white text-sm text-right">{value ?? '-'}</span>
          </div>
        ))}
      </div>
    </div>
  )
}
