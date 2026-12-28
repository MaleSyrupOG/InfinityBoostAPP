import { GAME_ROLE_LABELS } from '../../../utils/wow-constants'

export { BOOST_STEPS } from '../../../utils/boostSteps'

export const ROLE_DISPLAY: Record<string, string> = {
  ...GAME_ROLE_LABELS,
  dps: 'DPS',
  lead: 'Leader',
}

