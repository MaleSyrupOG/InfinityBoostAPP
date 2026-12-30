import type { ReactNode } from 'react'
import { Link, useParams } from 'react-router'
import type { AxiosResponse } from 'axios'
import type { UseQueryResult } from '@tanstack/react-query'
import type { RunCrew } from '../../services/api'
import { useRunCrew } from '../../hooks/useRunCrew'
import { runNumber } from '../../utils/raids'
import { FailedQuery } from '../ui/QueryError'
import StatusBadge from '../ui/StatusBadge'

const isNotThere = (query: UseQueryResult<AxiosResponse<RunCrew>>) =>
  (query.error as { response?: { status?: number } } | null)?.response?.status === 404

/** The page of one run in a panel: its heading and, once it is read, what `children` makes of it. */
export default function RunHeading({ back, children }: { back: { to: string; label: string }; children: (crew: RunCrew, number: string) => ReactNode }) {
  const number = runNumber(useParams<{ number: string }>().number)
  const query = useRunCrew(number)
  const crew = query.data?.data
  return (
    <div className="space-y-4 sm:space-y-6 max-w-6xl">
      <Link to={back.to} className="text-gray-400 hover:text-wow-gold min-h-[44px] inline-flex items-center">← {back.label}</Link>
      {isNotThere(query) ? <p className="card p-6 text-center text-gray-400">There is no run with this number.</p>
        : query.isLoadingError ? <FailedQuery query={query} what="this run" />
          : !crew ? <div className="h-56 bg-wow-accent/40 rounded animate-pulse" aria-hidden="true" />
            : (
              <>
                <header>
                  <p className="text-gray-400 flex items-center gap-2">{crew.run.name} <StatusBadge kind="run" status={crew.run.status} /></p>
                  <h1 className="text-2xl sm:text-3xl font-bold break-words">{crew.run.service.name}</h1>
                </header>
                {children(crew, number)}
              </>
            )}
    </div>
  )
}
