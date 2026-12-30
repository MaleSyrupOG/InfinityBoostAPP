import BlockTitle from '../../../components/admin/charts/BlockTitle'
import { TIER_COLORS } from '../../../components/admin/charts/chartTheme'
import { DataTable, type Column } from '../../../components/admin/shared/DataTable'
import type { Customers as Data, TopCustomer } from '../../../services/api/analytics'
import { counted, formatGold, formatPercent, monthName } from '../../../utils/format'

const COLUMNS: Column<TopCustomer>[] = [
  { key: 'name', header: 'Customer', sortable: true },
  {
    key: 'tier', header: 'Tier', sortable: true,
    render: (row) => <span className={`px-2 py-0.5 rounded text-xs ${TIER_COLORS[row.tier]}`}>{row.tier_name}</span>,
    csvValue: (row) => row.tier_name,
  },
  {
    key: 'total_gold_spent', header: 'Gold Spent', sortable: true,
    render: (row) => <span className="text-wow-gold">{formatGold(row.total_gold_spent)}</span>,
  },
  {
    key: 'order_count', header: 'Orders', sortable: true,
    render: (row) => <span className="font-mono">{row.order_count}</span>,
  },
  {
    key: 'avg_order_value', header: 'Avg Order', sortable: true,
    render: (row) => <span>{formatGold(row.avg_order_value)}</span>,
  },
  { key: 'first_order', header: 'First Order', sortable: true },
  { key: 'last_order', header: 'Last Order', sortable: true },
]

/** Whether the ones of a month came back, as somebody would say it. A percentage of a few says nothing. */
function cameBack({ month, customers, came_back, percent }: Data['months'][number]): string {
  if (percent !== null) return `Of the ${counted(customers, 'customer')} who bought for the first time in ${monthName(month)}, ${formatPercent(percent)} have bought again.`
  const again = came_back === 0 ? 'nobody has' : came_back === 1 ? '1 has' : `${came_back} have`
  return `${counted(customers, 'customer')} bought for the first time in ${monthName(month)}, too few for a percentage: ${again} bought again.`
}

/** Who the customers of the platform are, what they spend and whether they come back. */
export default function Customers({ data }: { data: Data }) {
  const figures: [string, string | number, string][] = [
    ['Customers', data.customers, 'text-blue-400'], ['Avg Lifetime Value', formatGold(data.average_gold), 'text-wow-gold'],
    ['Avg Orders/Customer', data.average_orders, 'text-purple-400'], ['Avg Days Between Orders', data.average_days_between ?? '—', 'text-white'],
  ]
  return (
    <div className="card p-6">
      <BlockTitle days="All time, completed orders only">Customers</BlockTitle>
      {data.customers === 0 ? (
        <p className="text-gray-400 text-center py-4">Nobody has a completed order yet.</p>
      ) : (
        <>
          <div className="grid grid-cols-2 xl:grid-cols-4 gap-4 mb-6">
            {figures.map(([label, value, color]) => (
              <div key={label} className="bg-midnight-deep rounded-lg px-2 py-4 text-center">
                <div className={`text-lg sm:text-2xl font-bold ${color}`}>{value}</div>
                <div className="text-xs text-gray-400">{label}</div>
              </div>
            ))}
          </div>

          <h4 className="text-sm text-gray-400 mb-3">Loyalty Tiers</h4>
          <div className="grid grid-cols-2 sm:grid-cols-5 gap-3 mb-6">
            {data.tiers.map(({ tier, name, customers }) => (
              <div key={tier} className={`rounded-lg p-3 text-center ${TIER_COLORS[tier]}`}>
                <div className="text-xl font-bold">{customers}</div>
                <div className="text-xs">{name}</div>
              </div>
            ))}
          </div>

          <h4 id="come-back" className="text-sm text-gray-400 mb-3">Do they come back? The first orders of the last 6 months</h4>
          {data.months.length === 0 ? (
            <p className="text-sm mb-6">Nobody bought for the first time in the last 6 months.</p>
          ) : (
            <ul aria-labelledby="come-back" className="space-y-1.5 text-sm mb-6">
              {data.months.map((month) => <li key={month.month}>{cameBack(month)}</li>)}
            </ul>
          )}

          <h4 className="text-sm text-gray-400 mb-2">
            Top Customers by Gold Spent{data.customers > data.top_customers.length && `, the first ${data.top_customers.length} of ${data.customers}`}
          </h4>
          <DataTable<TopCustomer>
            columns={COLUMNS}
            data={data.top_customers}
            searchPlaceholder="Search customers..."
            searchKeys={['name']}
            emptyMessage="No customers found"
            exportFilename="top-customers"
          />
        </>
      )}
    </div>
  )
}
