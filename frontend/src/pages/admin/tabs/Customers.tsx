import { DataTable, type Column } from '../../../components/admin/shared/DataTable'
import BlockTitle from '../../../components/ui/BlockTitle'
import StatCard, { StatCards } from '../../../components/ui/StatCard'
import type { Customers as Data, TopCustomer } from '../../../services/api/analytics'
import { counted, formatDay, formatGold, formatPercent, goldColor, monthName } from '../../../utils/format'
import { TIER_COLORS } from '../../../utils/status'

const COLUMNS: Column<TopCustomer>[] = [
  { key: 'name', header: 'Customer', sortable: true },
  {
    key: 'tier', header: 'Tier', sortable: true,
    render: (row) => <span className={`px-2 py-0.5 rounded text-xs font-medium ${TIER_COLORS[row.tier]}`}>{row.tier_name}</span>,
    csvValue: (row) => row.tier_name,
  },
  {
    key: 'total_gold_spent', header: 'Gold Paid', sortable: true,
    render: (row) => <span className={goldColor(row.total_gold_spent)}>{formatGold(row.total_gold_spent)}</span>,
  },
  {
    key: 'order_count', header: 'Orders', sortable: true,
    render: (row) => <span className="font-mono">{row.order_count}</span>,
  },
  {
    key: 'avg_order_value', header: 'Average Order', sortable: true,
    render: (row) => <span className={goldColor(row.avg_order_value)}>{formatGold(row.avg_order_value)}</span>,
  },
  {
    key: 'first_order', header: 'First Order', sortable: true,
    render: (row) => <span className="whitespace-nowrap">{formatDay(row.first_order)}</span>,
  },
  {
    key: 'last_order', header: 'Last Order', sortable: true,
    render: (row) => <span className="whitespace-nowrap">{formatDay(row.last_order)}</span>,
  },
]

/** Whether the ones of a month came back, as somebody would say it. A percentage of a few says nothing. */
function cameBack({ month, customers, came_back, percent }: Data['months'][number]): string {
  if (percent !== null) return `Of the ${counted(customers, 'customer')} who bought for the first time in ${monthName(month)}, ${formatPercent(percent)} have bought again.`
  const again = came_back === 0 ? 'nobody has' : came_back === 1 ? '1 has' : `${came_back} have`
  return `${counted(customers, 'customer')} bought for the first time in ${monthName(month)}, too few for a percentage: ${again} bought again.`
}

/** Who the customers of the platform are, what they spend and whether they come back. */
export default function Customers({ data }: { data: Data }) {
  return (
    <div className="card p-4 sm:p-6">
      <BlockTitle days="All time, completed orders only">Customers</BlockTitle>
      {data.customers === 0 ? (
        <p className="text-sm text-gray-400 text-center py-4">Nobody has a completed order yet</p>
      ) : (
        <>
          <div className="mb-6">
            <StatCards className="xl:grid-cols-4">
              <StatCard label="Customers" value={data.customers} color="text-blue-400" />
              <StatCard label="Average Lifetime Value" value={formatGold(data.average_gold)} color={goldColor(data.average_gold)} />
              <StatCard label="Average Orders per Customer" value={data.average_orders} color="text-purple-400" />
              <StatCard label="Average Days Between Orders" value={data.average_days_between} />
            </StatCards>
          </div>

          <h3 className="text-sm text-gray-400 mb-3">Loyalty Tiers</h3>
          <div className="grid grid-cols-2 sm:grid-cols-5 gap-3 mb-6">
            {data.tiers.map(({ tier, name, customers }) => (
              <div key={tier} className={`rounded-lg p-3 text-center ${TIER_COLORS[tier]}`}>
                <div className="text-xl font-bold">{customers}</div>
                <div className="text-xs">{name}</div>
              </div>
            ))}
          </div>

          <h3 id="come-back" className="text-sm text-gray-400 mb-3">Do they come back? The first orders of the last 6 months</h3>
          {data.months.length === 0 ? (
            <p className="text-sm text-gray-400 mb-6">Nobody bought for the first time in the last 6 months</p>
          ) : (
            <ul aria-labelledby="come-back" className="space-y-1.5 text-sm mb-6">
              {data.months.map((month) => <li key={month.month}>{cameBack(month)}</li>)}
            </ul>
          )}

          <h3 className="text-sm text-gray-400 mb-2">
            Top Customers by Gold Paid{data.customers > data.top_customers.length && `, the first ${data.top_customers.length} of ${data.customers}`}
          </h3>
          <DataTable<TopCustomer>
            columns={COLUMNS}
            data={data.top_customers}
            searchPlaceholder="Search customers..."
            searchKeys={['name']}
            emptyMessage="No customers yet"
            exportFilename="top-customers"
          />
        </>
      )}
    </div>
  )
}
