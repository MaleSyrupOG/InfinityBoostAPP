import { useQuery } from '@tanstack/react-query'
import { advertiserPaymentsApi } from '../../services/api'
import { ROUTES } from '../../constants/routes'
import { ADVERTISER_PAGES } from '../../utils/panels'
import PanelSidebar, { type PanelMenuProps } from '../PanelSidebar'

export default function AdvertiserSidebar(props: PanelMenuProps) {
  const { data: paymentsData } = useQuery({
    queryKey: ['advertiser-payments'],
    queryFn: () => advertiserPaymentsApi.getMyPayments(),
    refetchInterval: 10000,
  })

  return <PanelSidebar {...props} pages={ADVERTISER_PAGES} badges={{ [ROUTES.advertiserEarnings]: paymentsData?.data?.pending?.length ?? 0 }} />
}
