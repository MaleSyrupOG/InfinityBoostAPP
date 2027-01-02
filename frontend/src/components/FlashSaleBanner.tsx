import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'
import { categoryName, FlashSale, marketingApi } from '../services/api'
import { ROUTES } from '../constants/routes'
import { saleText } from '../utils/price'
import CountdownTimer from './CountdownTimer'

function FlashSaleBanner() {
  const { data } = useQuery({
    queryKey: ['flashSales', 'homepage'],
    queryFn: () => marketingApi.getFlashSales(true),
    refetchInterval: 60000, // Refetch every minute
  })
  const sale: FlashSale | undefined = data?.data?.flash_sales?.[0] // Show the highest priority sale
  if (!sale) return null
  const category = sale.applies_to === 'category' ? sale.category : null

  return (
    <section aria-labelledby="flash-sale" className="rounded-xl bg-gradient-to-r from-red-700 to-orange-700 p-4 sm:px-6 mb-6">
      <div className="flex flex-col md:flex-row items-center justify-between gap-4 text-center md:text-left">
        <div className="min-w-0">
          <h2 id="flash-sale" className="text-lg sm:text-xl font-bold text-white">
            Flash Sale <span className="ml-1 inline-block rounded-full bg-white px-2 py-0.5 font-body text-sm text-red-700">{saleText(sale)}</span>
          </h2>
          <p className="mt-1 text-sm sm:text-base text-white break-words">
            {sale.name}{sale.description && `: ${sale.description}`}{category && ` · ${categoryName(category)}`}
          </p>
        </div>
        <p className="shrink-0 text-sm text-white">Ends in <CountdownTimer endTime={sale.ends_at} className="ml-1 text-base" /></p>
        <Link to={category ? `${ROUTES.services}?category=${category}` : ROUTES.services} className="btn-primary shrink-0 text-sm">Browse Services</Link>
      </div>
    </section>
  )
}

export default FlashSaleBanner
