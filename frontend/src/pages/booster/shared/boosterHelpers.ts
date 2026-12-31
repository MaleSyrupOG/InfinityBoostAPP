import { characterOf } from '../../../utils/format'

export { BOOST_STEPS } from '../../../utils/boostSteps'

interface Character { character_name: string | null; character_realm: string | null; region?: string }

/** The character of an order, as every row says it: "Thrall-Illidan (EU)". The ones that are completed come without their region. */
export const characterInRow = ({ region, ...character }: Character) => `${characterOf(character)}${region ? ` (${region.toUpperCase()})` : ''}`
