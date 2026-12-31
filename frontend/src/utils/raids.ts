import type { SeatOfOrder } from '../services/api/raids'

/** The number of a run in an address. Its name works too: people copy "RUN-12". */
export const runNumber = (written = ''): string => written.replace(/^run-/i, '')

/** How the header and the breadcrumb of a panel call the page of a run. Without a number it is the list. */
export const runPageTitle = (written?: string): string => (written ? `RUN-${runNumber(written)}` : 'Raid Runs')

/** What an order bought in a run, and if its customer does not go, for the admins. */
export const seatText = ({ seat, item, is_absent, bosses_total }: SeatOfOrder): string =>
  `${seat}${item ? ` with ${item}` : ''}${is_absent ? bosses_total ? ' · did not come' : ' · cannot come' : ''}`
