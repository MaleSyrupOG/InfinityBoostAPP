import { useQuery } from '@tanstack/react-query'
import { useAuth } from '../../../context/AuthContext'
import { adminApi } from '../../../services/api'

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
}

const formatDate = (dateString: string) =>
  new Date(dateString).toLocaleDateString('en-US', {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })

export default function TransactionsTab() {
  const { user, isAuthenticated } = useAuth()

  const { data: transactionsData, isLoading: transactionsLoading } = useQuery({
    queryKey: ['admin-transactions'],
    queryFn: () => adminApi.listTransactions({ page_size: 100 }),
    enabled: isAuthenticated && user?.role === 'admin',
  })

  const { data: transactionStatsData } = useQuery({
    queryKey: ['admin-transaction-stats'],
    queryFn: () => adminApi.getTransactionStats(),
    enabled: isAuthenticated && user?.role === 'admin',
  })

  return (
    <div className="space-y-4 sm:space-y-6">
      {/* Transaction Stats */}
      {transactionStatsData?.data && (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3 sm:gap-4">
          <div className="card p-4 sm:p-6">
            <div className="text-lg sm:text-2xl font-bold text-green-400">
              {(transactionStatsData.data.total_payments_received || 0).toLocaleString()}g
            </div>
            <div className="text-gray-400 text-xs sm:text-sm">Payments Received</div>
          </div>
          <div className="card p-4 sm:p-6">
            <div className="text-lg sm:text-2xl font-bold text-red-400">
              {(transactionStatsData.data.total_refunds || 0).toLocaleString()}g
            </div>
            <div className="text-gray-400 text-xs sm:text-sm">Refunds</div>
          </div>
          <div className="card p-4 sm:p-6">
            <div className="text-lg sm:text-2xl font-bold text-blue-400">
              {(transactionStatsData.data.total_payouts || 0).toLocaleString()}g
            </div>
            <div className="text-gray-400 text-xs sm:text-sm">Booster Payouts</div>
          </div>
          <div className="card p-4 sm:p-6">
            <div className="text-lg sm:text-2xl font-bold text-wow-gold">
              {(transactionStatsData.data.net_gold || 0).toLocaleString()}g
            </div>
            <div className="text-gray-400 text-xs sm:text-sm">Net Gold</div>
          </div>
        </div>
      )}

      {/* Top Receiving Characters */}
      {transactionStatsData?.data?.top_receiving_characters?.length > 0 && (
        <div className="card p-4 sm:p-6">
          <h3 className="text-base sm:text-lg font-bold mb-3">Top Receiving Characters</h3>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
            {transactionStatsData?.data?.top_receiving_characters?.map((char: { character: string; realm: string; total_gold: number; transaction_count: number }, i: number) => (
              <div key={i} className="bg-wow-accent rounded p-3">
                <div className="font-bold">{char.character}-{char.realm}</div>
                <div className="text-wow-gold">{char.total_gold.toLocaleString()}g</div>
                <div className="text-xs text-gray-400">{char.transaction_count} transactions</div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Transactions List */}
      <div className="card p-4 sm:p-6">
        <h2 className="text-lg sm:text-xl font-bold mb-4">Transaction History</h2>
        {transactionsLoading ? (
          <div className="text-center py-8 text-gray-400">Loading...</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr className="text-left text-gray-400 border-b border-gray-700">
                  <th className="pb-3 pr-4">Date</th>
                  <th className="pb-3 pr-4">Order</th>
                  <th className="pb-3 pr-4">Type</th>
                  <th className="pb-3 pr-4">Amount</th>
                  <th className="pb-3 pr-4">Received By</th>
                  <th className="pb-3 pr-4">Method</th>
                  <th className="pb-3">Confirmed By</th>
                </tr>
              </thead>
              <tbody>
                {(transactionsData?.data?.transactions || []).map((t: Transaction) => (
                  <tr key={t.id} className="border-b border-gray-800">
                    <td className="py-3 pr-4 text-sm text-gray-400">
                      {formatDate(t.created_at)}
                    </td>
                    <td className="py-3 pr-4 font-mono text-sm">
                      {t.order_number || '-'}
                    </td>
                    <td className="py-3 pr-4">
                      <span className={`px-2 py-1 rounded text-xs ${
                        t.type === 'payment' ? 'bg-green-500/20 text-green-400' :
                        t.type === 'refund' ? 'bg-red-500/20 text-red-400' :
                        'bg-blue-500/20 text-blue-400'
                      }`}>
                        {t.type}
                      </span>
                    </td>
                    <td className="py-3 pr-4 text-wow-gold font-bold">
                      {t.gold_amount.toLocaleString()}g
                    </td>
                    <td className="py-3 pr-4 text-sm">
                      {t.character_received}-{t.realm_received}
                    </td>
                    <td className="py-3 pr-4 text-sm text-gray-400">
                      {t.payment_method || '-'}
                    </td>
                    <td className="py-3 text-sm text-gray-400">
                      {t.confirmed_by_discord_username || '-'}
                    </td>
                  </tr>
                ))}
                {(!transactionsData?.data?.transactions || transactionsData.data.transactions.length === 0) && (
                  <tr>
                    <td colSpan={7} className="py-8 text-center text-gray-400">
                      No transactions recorded yet
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  )
}
