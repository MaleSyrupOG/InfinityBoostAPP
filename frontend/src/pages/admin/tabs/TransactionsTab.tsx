import { counted, formatDateTime, formatGold } from '../../../utils/format'
import { useState, type ReactNode } from 'react'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useAsked } from '../../../hooks/useAsked'
import { everyPage } from '../../../utils/everyPage'
import { useAuth } from '../../../context/AuthContext'
import { hasRole } from '../../../services/api/auth'
import { adminApi, type Transaction } from '../../../services/api'
import { DataTable, type Column, DetailRow, SlidePanel } from '../../../components/admin/shared'
import OrderLink from '../../../components/admin/OrderLink'
import PageHead from '../../../components/admin/PageHead'
import BlockTitle from '../../../components/ui/BlockTitle'
import { FailedQuery } from '../../../components/ui/QueryError'
import StatCard, { StatCards } from '../../../components/ui/StatCard'
import ArrivedMail from '../../../components/addon/ArrivedMail'
import HandOverDecision, { type Deciding } from '../../../components/admin/HandOverDecision'
import { ANOTHER_ADMIN_WRITES } from '../../../utils/permissions'
import { nameOfKey } from '../../../utils/wow-constants'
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
      row.order_number ? <OrderLink number={row.order_number} id={row.order_id} /> : <span>—</span>
    ),
  },
  {
    key: 'type',
    header: 'Type',
    sortable: true,
    render: (row) => (
      <span className={`px-2 py-0.5 rounded text-xs font-medium whitespace-nowrap ${typeStyles[row.type]}`}>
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
      <span className="text-gray-400">{row.payment_method ? nameOfKey(row.payment_method) : '—'}</span>
    ),
    csvValue: (row) => (row.payment_method ? nameOfKey(row.payment_method) : ''),
  },
  {
    key: 'confirmed_by_discord_username',
    header: 'Confirmed By',
    render: (row) => (
      <span className="text-gray-400">{row.confirmed_by_discord_username ?? '—'}</span>
    ),
  },
]

export default function TransactionsTab() {
  const { user, isAuthenticated } = useAuth()
  const [selectedTransaction, setSelectedTransaction] = useState<Transaction | null>(null)
  const [deciding, setDeciding] = useState<Deciding | null>(null)

  const { asked, forApi, ask } = useAsked()

  const transactionsQuery = useQuery({
    queryKey: ['admin-transactions', forApi],
    queryFn: () => adminApi.listTransactions(forApi),
    enabled: isAuthenticated && hasRole(user, 'admin'),
    placeholderData: keepPreviousData,
  })
  const { data: transactionsData, isPlaceholderData } = transactionsQuery

  const statsQuery = useQuery({
    queryKey: ['admin-transaction-stats'],
    queryFn: () => adminApi.getTransactionStats(),
    enabled: isAuthenticated && hasRole(user, 'admin'),
  })

  const stats = statsQuery.data?.data
  /** Gold, and white when there is none. */
  const gold = (amount?: number | null) => ({ value: stats && formatGold(amount ?? 0), color: amount ? 'text-wow-gold' : undefined })
  const receivers = stats?.top_receiving_characters ?? []

  return (
    <div className="space-y-4 sm:space-y-6">
      <PageHead />

      {/* Each one is the sum of its rows in the table */}
      {statsQuery.isLoadingError ? <FailedQuery query={statsQuery} what="the gold totals" /> : (
        <div role="group" aria-label="The gold of the platform">
          <StatCards className="xl:grid-cols-5 max-xl:[&>:last-child]:col-span-2">
            <StatCard label="Payments Received" {...gold(stats?.total_payments_received)} />
            <StatCard label="Refunds" {...gold(stats?.total_refunds)} />
            <StatCard label="Booster Payouts" {...gold(stats?.total_payouts)} />
            <StatCard label="Advertiser Payouts" {...gold(stats?.total_advertiser_payouts)} />
            <StatCard
              label="Net Gold" {...gold(stats?.net_gold)}
              note={(
                <>
                  {!!stats?.pending_refunds && <span className="block text-amber-300">{formatGold(stats.pending_refunds)} of it goes back to customers</span>}
                  Includes unfinished orders and gold still owed, which Platform Earnings leaves out.
                </>
              )}
            />
          </StatCards>
        </div>
      )}

      <RefundsToSend isSettled={!statsQuery.isLoading} />

      <div className="card p-4 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-x-3">
          <BlockTitle>All Transactions</BlockTitle>
          {/* What it opens needs the whole line */}
          <div className="mb-4 has-[section]:w-full"><ArrivedMail /></div>
        </div>
        <DataTable
          columns={columns}
          data={transactionsData?.data?.transactions ?? []}
          isLoading={transactionsQuery.isLoading}
          from={{ query: transactionsQuery, what: 'the transactions' }}
          searchPlaceholder="Search by order, person or type..."
          searchKeys={['order_number', 'type_name', 'received_by', 'confirmed_by_discord_username']}
          onRowClick={(row) => setSelectedTransaction(row)}
          emptyMessage="No transactions yet"
          exportFilename="transactions"
          pages={{
            asked, ask, total: transactionsData?.data?.total ?? 0, isOld: isPlaceholderData,
            every: () => everyPage<Transaction>(100, (page) => adminApi.listTransactions({ ...forApi, page, page_size: 100 }).then(({ data }) => ({ rows: data.transactions, total: data.total }))),
          }}
        />
      </div>

      {receivers.length > 0 && (
        <div className="card p-4 sm:p-6">
          <BlockTitle>Top Receiving Characters</BlockTitle>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
            {receivers.map((char) => (
              <div key={`${char.character}-${char.realm}`} className="bg-wow-accent rounded-lg p-3">
                <div className="font-bold break-words">{char.character}-{char.realm}</div>
                <div className="text-wow-gold">{formatGold(char.total_gold)}</div>
                <div className="text-xs text-gray-400">{counted(char.transaction_count, 'transaction')}</div>
              </div>
            ))}
          </div>
        </div>
      )}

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
                className="btn-danger mt-6 text-sm"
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
  // What it does not have has no line
  const fields: [name: string, value: ReactNode][] = [
    ['Order', transaction.order_number && <OrderLink number={transaction.order_number} id={transaction.order_id} />],
    ['Date', formatDateTime(transaction.created_at)],
    ['Received By', transaction.received_by],
    ['With the Character', transaction.received_with],
    ['Method', transaction.payment_method && nameOfKey(transaction.payment_method)],
    ['Confirmed By', transaction.confirmed_by_discord_username],
    ['Confirmed', transaction.confirmed_at && formatDateTime(transaction.confirmed_at)],
    ['Paid by the Character', transaction.paid_by_character && [transaction.paid_by_character, transaction.paid_by_realm].filter(Boolean).join('-')],
    ['Service', transaction.service_name],
    ['Notes', transaction.notes],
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

      <div className="space-y-3">
        {fields.filter(([, value]) => value).map(([name, value]) => (
          <DetailRow key={name} label={name}><span className="text-white text-sm text-right min-w-0 break-words">{value}</span></DetailRow>
        ))}
      </div>
    </div>
  )
}
