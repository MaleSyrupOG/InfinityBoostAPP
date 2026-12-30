import { Link } from 'react-router'
import { ROUTES } from '../../constants/routes'
import CloseRun from '../../components/raids/CloseRun'
import LeaderForm from '../../components/raids/LeaderForm'
import RunHeading from '../../components/raids/RunHeading'
import RunReport from '../../components/raids/RunReport'
import RunTable from '../../components/raids/RunTable'
import StartRun from '../../components/raids/StartRun'
import { RunCustomers, RunFacts, RunNeeds, RunPay, RunSeats } from '../../components/raids/RunFacts'

/** A run for the admins: the table of its leader, who leads it, its night from Start to Close, and its seats with their payments. */
export default function AdminRunPage() {
  return (
    <RunHeading back={{ to: ROUTES.adminRaids, label: 'Raid Runs' }}>
      {(crew, number) => (
        <div key={number} className="grid grid-cols-1 lg:grid-cols-2 gap-4 sm:gap-6 items-start">
          <div className="space-y-4 sm:space-y-6 min-w-0">
            <RunFacts crew={crew} />
            {crew.run.status === 'scheduled' && <StartRun crew={crew} number={number} />}
            <RunReport crew={crew} number={number} />
            <CloseRun crew={crew} number={number} />
            {crew.can_choose_leader && <LeaderForm crew={crew} number={number} />}
            <RunNeeds crew={crew} />
            <RunPay crew={crew} isForAdmin />
            <p className="text-sm text-gray-400">
              To boost in it yourself, <Link to={ROUTES.boosterRaidRun(crew.run.number)} className="text-wow-gold hover:underline">open it as a booster</Link>.
            </p>
          </div>
          <div className="space-y-4 sm:space-y-6 min-w-0">
            <RunTable crew={crew} number={number} />
            {crew.customers && <RunCustomers customers={crew.customers} isReported={!!crew.report} />}
            {crew.seats && <RunSeats seats={crew.seats} />}
          </div>
        </div>
      )}
    </RunHeading>
  )
}
