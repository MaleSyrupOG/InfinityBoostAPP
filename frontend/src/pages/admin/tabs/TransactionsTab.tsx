import PageTitle from '../../../components/PageTitle'
import { counted, formatDateTime, formatGold } from '../../../utils/format'
import { useState, type ReactNode } from 'react'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useAsked } from '../../../hooks/useAsked'
import { everyPage } from '../../../utils/everyPage'
import { useAuth } from '../../../context/AuthContext'
import { hasRole } from '../../../services/api/auth'
import { adminApi, type Transaction } from '../../../services/api'
import { DataTable, type Column, SlidePanel } from '../../../components/admin/shared'
import OrderLink from '../../../components/admin/OrderLink'
import QueryError from '../../../components/ui/QueryError'
import ArrivedMail from '../../../components/addon/ArrivedMail'
import HandOverDecision, { type Deciding } from '../../../components/admin/HandOverDecision'
import { ANOTHER_ADMIN_WRITES } from '../../../utils/permissions'
import RefundsToSend from './RefundsToSend'

const typeStyles: Record<Transaction['type'], string> = {
  payment: 'bg-green-500/20 text-green-400',
  refund: 'bg-red-500/20 text-red-400',
  payout: 'bg-blue-500/20 text-blue-400',
  advertiser_payout: 'bg-purple-500/20 text-purple-400',
  commission_kept: 'bg-purple-500/20 text-purple-400',
  paid_back: 'bg-orange-500/20 text-orange-400',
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
      <span className={`px-2 py-1 rounded text-xs whitespace-nowrap ${typeStyles[row.type]}`}>
        {row.type_name}
      </span>
    ),
    csvValue: (row) => row.type_name,
  },
  {
    key: 'gold_amount',
    header: 'Amount',
    sortable: true,
    render: (row) => (
      <span className={`font-bold ${row.gold_amount < 0 ? 'text-red-400' : 'text-wow-gold'}`}>{formatGold(row.gold_amount)}</span>
    ),
  },
  {
    key: 'received_by',
    header: 'Received By',
    render: (row) => (
      <span className="break-words">
        {row.received_by}
        {row.received_with && <span className="block text-xs text-gray-400">{row.received_with}</span>}
      </span>
    ),
    csvValue: (row) => row.received_with ? `${row.received_by} (${row.received_with})` : row.received_by,
  },
  {
    key: 'payment_method',
    header: 'Method',
    render: (row) => (
      <span className="text-gray-400 capitalize">{row.payment_method ?? '-'}</span>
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
    <div className="grid grid-cols-2 xl:grid-cols-5 gap-3 sm:gap-4">
      {Array.from({ length: 5 }).map((_, i) => (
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

  const stats = transactionStatsData?.data
  // Each one is the sum of its rows in the table
  const figures = stats && [
    { label: 'Payments Received', value: stats.total_payments_received, color: 'text-green-400' },
    { label: 'Refunds', value: stats.total_refunds, color: 'text-red-400' },
    { label: 'Booster Payouts', value: stats.total_payouts, color: 'text-blue-400' },
    { label: 'Advertiser Payouts', value: stats.total_advertiser_payouts, color: 'text-purple-400' },
    { label: 'Net Gold', value: stats.net_gold, color: 'text-wow-gold', of: stats.pending_refunds && `${formatGold(stats.pending_refunds)} of it goes back to customers` },
  ]

  return (
    <div className="space-y-4 sm:space-y-6">
      <PageTitle />

      {statsLoading ? (
        <StatsCardSkeleton />
      ) : figures ? (
        <div role="group" aria-label="The gold of the platform" className="grid grid-cols-2 xl:grid-cols-5 gap-3 sm:gap-4">
          {figures.map((card) => (
            <div key={card.label} className="card p-3 sm:p-5 last:col-span-2 xl:last:col-span-1">
              <div className={`text-base sm:text-2xl xl:text-lg 2xl:text-2xl font-bold ${card.color}`}>
                {formatGold(card.value ?? 0)}
              </div>
              <div className="text-gray-400 text-xs sm:text-sm">{card.label}</div>
              {!!card.of && <div className="text-xs text-amber-300 mt-1">{card.of}</div>}
            </div>
          ))}
        </div>
      ) : null}

      <RefundsToSend isSettled={!statsLoading} />

      {/* Top Receiving Characters */}
      {!!stats?.top_receiving_characters?.length && (
        <div className="card p-4 sm:p-6">
          <h3 className="text-base sm:text-lg font-bold mb-3">Top Receiving Characters</h3>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
            {stats.top_receiving_characters.map((char, i) => (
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
            searchPlaceholder="Search by order, person or type..."
            searchKeys={['order_number', 'type_name', 'received_by', 'confirmed_by_discord_username']}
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
  const fields: Array<{ label: string; value: ReactNode }> = [
    { label: 'Order Number', value: transaction.order_number && <OrderLink number={transaction.order_number} id={transaction.order_id} /> },
    { label: 'Date', value: formatDateTime(transaction.created_at) },
    { label: 'Received By', value: transaction.received_by },
    ...(transaction.received_with ? [{ label: 'With the Character', value: transaction.received_with }] : []),
    { label: 'Payment Method', value: transaction.payment_method && <span className="capitalize">{transaction.payment_method}</span> },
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
        <span className={`px-3 py-1 rounded text-sm font-medium ${typeStyles[transaction.type]}`}>
          {transaction.type_name}
        </span>
        <span className={`font-bold text-lg ${transaction.gold_amount < 0 ? 'text-red-400' : 'text-wow-gold'}`}>
          {formatGold(transaction.gold_amount)}
        </span>
      </div>

      {/* Detail fields */}
      <div className="space-y-3">
        {fields.map(({ label, value }) => (
          <div key={label} className="flex justify-between items-start gap-4">
            <span className="text-gray-400 text-sm shrink-0">{label}</span>
            <span className="text-white text-sm text-right min-w-0 break-words">{value ?? '-'}</span>
          </div>
        ))}
      </div>
    </div>
  )
}
