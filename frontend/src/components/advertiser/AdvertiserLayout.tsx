import { ROUTES } from '../../constants/routes'
import PageSkeleton from '../admin/PageSkeleton'
import PanelLayout from '../PanelLayout'
import AdvertiserSidebar from './AdvertiserSidebar'
import AdvertiserStatsBar from './AdvertiserStatsBar'

export default function AdvertiserLayout() {
  return <PanelLayout home={ROUTES.advertiser} name="Advertiser" Menu={AdvertiserSidebar} skeleton={<PageSkeleton rows={5} />} bar={<AdvertiserStatsBar />} />
}
