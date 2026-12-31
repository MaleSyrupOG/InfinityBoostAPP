import { ROUTES } from '../../constants/routes'
import PanelLayout from '../PanelLayout'
import BoosterSidebar from './BoosterSidebar'
import BoosterPageSkeleton from './BoosterPageSkeleton'

export default function BoosterLayout() {
  return <PanelLayout home={ROUTES.booster} name="Booster" Menu={BoosterSidebar} skeleton={<BoosterPageSkeleton />} />
}
