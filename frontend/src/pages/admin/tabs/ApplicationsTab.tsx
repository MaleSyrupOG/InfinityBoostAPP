import PageTitle from '../../../components/PageTitle'
import { formatDateTime } from '../../../utils/format'
import { useEffect, useState, type ReactNode } from 'react'
import { Link, useLocation } from 'react-router'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { ROUTES } from '../../../constants/routes'
import { useAuth } from '../../../context/AuthContext'
import { useAsked } from '../../../hooks/useAsked'
import { hasPermission, hasRole } from '../../../services/api/auth'
import {
  boosterApplicationsApi,
  advertiserApplicationsApi,
  BoosterApplication, BoosterApplicationReview,
  AdvertiserApplication, categoryName,
} from '../../../services/api'
import { DataTable, type Column, SlidePanel, ConfirmAction, Tabs, tabPanel, useToast } from '../../../components/admin/shared'
import { FailedQuery } from '../../../components/ui/QueryError'
import StatusBadge from '../../../components/ui/StatusBadge'
import { apiReason } from '../../../utils/apiError'
import { QUESTIONS, stateOf, WITH_NOTES } from '../../../utils/status'
import { otherThan, type Kind as Role } from '../../../utils/applications'

// Nothing puts one in review. An old one that is says so in the list
const STATUS_OPTIONS = ['pending', 'approved', 'rejected'] as const

type Application = BoosterApplication | AdvertiserApplication

/** What only one of the two kinds has. */
interface Kind<T extends Application> {
  name: Role
  api: {
    list: (status?: string) => Promise<T[]>
    get: (id: string) => Promise<{ data: T }>
    review: (id: string, data: BoosterApplicationReview) => Promise<unknown>
    delete: (id: string) => Promise<unknown>
  }
  /** Of its list, and of how many wait: the menu and Command Center read that one too. */
  keys: { list: string; stats: string }
  columns: Column<T>[]
  details: (app: T) => ReactNode
  /** What only this one asks to write about, and what they wrote. */
  wrote?: (app: T) => [question: string, answer: string]
}

const BOOSTERS: Kind<BoosterApplication> = {
  name: 'booster',
  api: boosterApplicationsApi,
  keys: { list: 'admin-applications', stats: 'admin-application-stats' },
  columns: [
    {
      key: 'specialties',
      header: 'Specialties',
      render: (app) => (
        <div className="flex flex-wrap gap-1">
          {app.specialties.slice(0, 2).map((s) => (
            <span key={s} className="text-xs bg-wow-accent px-2 py-0.5 rounded">
              {categoryName(s)}
            </span>
          ))}
          {app.specialties.length > 2 && (
            <span className="text-xs text-gray-400">+{app.specialties.length - 2}</span>
          )}
        </div>
      ),
      csvValue: (app) => app.specialties.map(categoryName).join(', '),
    },
  ],
  details: (app) => (
    <>
      <DetailField label="Specialties">
        <div className="flex flex-wrap gap-1 mt-1">
          {app.specialties.map((s) => (
            <span key={s} className="text-xs bg-wow-accent px-2 py-1 rounded">
              {categoryName(s)}
            </span>
          ))}
        </div>
      </DetailField>
      {([['Raider.io', app.raiderio_url], ['Warcraftlogs', app.warcraftlogs_url]] as const).map(([label, url]) => url && (
        <DetailField key={label} label={label}>
          <a href={url} target="_blank" rel="noopener noreferrer" className="text-blue-400 hover:underline break-all text-sm">
            {url}
          </a>
        </DetailField>
      ))}
    </>
  ),
}

const ADVERTISERS: Kind<AdvertiserApplication> = {
  name: 'advertiser',
  api: advertiserApplicationsApi,
  keys: { list: 'admin-advertiser-applications', stats: 'admin-advertiser-application-stats' },
  columns: [
    {
      key: 'languages',
      header: 'Languages',
      render: (app) => (
        <div className="flex flex-wrap gap-1">
          {app.languages.slice(0, 2).map((lang) => (
            <span key={lang} className="text-xs bg-blue-600/30 px-2 py-0.5 rounded">
              {lang}
            </span>
          ))}
          {app.languages.length > 2 && (
            <span className="text-xs text-gray-400">+{app.languages.length - 2}</span>
          )}
        </div>
      ),
      csvValue: (app) => app.languages.join(', '),
    },
  ],
  details: (app) => (
    <>
      <DetailField label="Languages">
        <div className="flex flex-wrap gap-1 mt-1">
          {app.languages.map((lang) => (
            <span key={lang} className="max-w-full text-xs bg-blue-600/30 px-2 py-1 rounded">
              {lang}
            </span>
          ))}
        </div>
      </DetailField>
      {app.previous_communities && (
        <DetailField label="Previous Communities">
          <p className="text-sm text-gray-300">{app.previous_communities}</p>
        </DetailField>
      )}
    </>
  ),
  wrote: (app) => ['Why do they want to join?', app.why_join],
}

export default function ApplicationsTab() {
  const { user, isAuthenticated } = useAuth()
  // In the address: Command Center and Discord open the ones that wait. And the one that is open, which leads to the other one of whoever
  // asked for both
  const { filters, ask } = useAsked('tab', 'boosters', 'advertisers', 'application')
  const enabled = isAuthenticated && hasRole(user, 'admin')
  const open = filters.tab === 'advertisers' ? 'advertisers' : 'boosters'
  // An old address can ask for the ones in review, and the filter does not have them
  const status = STATUS_OPTIONS.find((one) => one === filters[open]) ?? ''

  const boosters = useQuery({ queryKey: [BOOSTERS.keys.stats], queryFn: () => boosterApplicationsApi.getStats(), enabled })
  const advertisers = useQuery({ queryKey: [ADVERTISERS.keys.stats], queryFn: () => advertiserApplicationsApi.getStats(), enabled })

  return (
    <div className="space-y-4 sm:space-y-6">
      <PageTitle />

      <div className="card p-4 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
          <Tabs
            label="Whose applications"
            tabs={([['boosters', 'Boosters', boosters], ['advertisers', 'Advertisers', advertisers]] as const).map(([id, name, { data }]) => ({
              id, name, more: data?.data && `${data.data.pending} pending`,
            }))}
            open={open}
            onOpen={(id) => ask({ tab: id === 'boosters' ? '' : id, application: '' })}
            panel="applications"
          />
          <select
            value={status}
            onChange={(e) => ask({ [open]: e.target.value })}
            className="select text-sm w-full sm:w-40"
            aria-label="Status"
          >
            <option value="">All Statuses</option>
            {STATUS_OPTIONS.map((s) => (
              <option key={s} value={s}>
                {stateOf('application', s).label}
              </option>
            ))}
          </select>
        </div>

        <div {...tabPanel('applications', open)}>
          {open === 'boosters'
            ? <Applications key={open} kind={BOOSTERS} status={status} openId={filters.application} onOpen={(application) => ask({ application })} />
            : <Applications key={open} kind={ADVERTISERS} status={status} openId={filters.application} onOpen={(application) => ask({ application })} />}
        </div>
      </div>
    </div>
  )
}

interface ApplicationsProps<T extends Application> {
  kind: Kind<T>
  status: string
  /** The one whose panel is open. */
  openId: string
  onOpen: (id: string) => void
}

/** The list of one of the two kinds, and the panel where one is answered. */
function Applications<T extends Application>({ kind: { name, api, keys, columns, details, wrote }, status, openId, onOpen }: ApplicationsProps<T>) {
  const { user, isAuthenticated } = useAuth()
  const queryClient = useQueryClient()
  const { addToast } = useToast()
  const [deleteTarget, setDeleteTarget] = useState<T | null>(null)
  const [asksToReject, setAsksToReject] = useState(false)
  const [adminNotes, setAdminNotes] = useState('')
  const title = name === 'booster' ? 'Booster' : 'Advertiser'

  const query = useQuery({
    queryKey: [keys.list, status],
    queryFn: () => api.list(status || undefined),
    enabled: isAuthenticated && hasRole(user, 'admin'),
  })
  // The filter can leave out the one that is asked for
  const listed = query.data?.find(({ id }) => id === openId)
  const alone = useQuery({
    queryKey: [keys.list, 'one', openId],
    queryFn: () => api.get(openId).then(({ data }) => data),
    enabled: !!openId && query.isFetched && !listed,
  })
  const selected: T | null = (openId && (listed ?? alone.data)) || null
  const close = () => onOpen('')
  // Of each one: not when the list is read again, while somebody writes them. The ones of an answer are read in the panel
  useEffect(() => {
    setAdminNotes('')
    setAsksToReject(false)
  }, [selected?.id])

  const readAgain = () => {
    queryClient.invalidateQueries({ queryKey: [keys.list] })
    queryClient.invalidateQueries({ queryKey: [keys.stats] })
  }

  const reviewMutation = useMutation({
    mutationFn: ({ id, data }: { id: string; data: BoosterApplicationReview }) => api.review(id, data),
    onSuccess: (_data, variables) => {
      readAgain()
      close()
      addToast({
        type: 'success',
        title: variables.data.approved ? 'Application approved' : 'Application rejected',
        message: `${title} application has been ${variables.data.approved ? 'approved' : 'rejected'}.`,
      })
    },
    onError: (error) => {
      addToast({ type: 'error', title: 'Review failed', message: apiReason(error, 'Could not review application. Try again.') })
    },
  })

  const deleteMutation = useMutation({
    mutationFn: (id: string) => api.delete(id),
    onSuccess: () => {
      readAgain()
      setDeleteTarget(null)
      close()
      addToast({ type: 'success', title: 'Application deleted', message: `${title} application has been removed.` })
    },
    onError: () => {
      addToast({ type: 'error', title: 'Delete failed', message: 'Could not delete application. Try again.' })
    },
  })

  const review = (approved: boolean) => reviewMutation.mutate({ id: selected!.id, data: { approved, admin_notes: adminNotes || undefined } })

  const everyColumn: Column<T>[] = [
    {
      key: 'discord_username',
      header: 'Discord',
      sortable: true,
      render: (app) => (
        <div>
          <div className="font-medium text-white">{app.discord_username}</div>
          <div className="text-xs text-gray-500">{app.discord_id}</div>
          {app.other && <OtherLink of={name} id={app.other.id}>Also as {name === 'booster' ? 'an advertiser' : 'a booster'}</OtherLink>}
        </div>
      ),
      csvValue: (app) => app.discord_username,
    },
    {
      key: 'character_name',
      header: 'Character',
      sortable: true,
      render: (app) => (
        <div>
          <div className="text-white">{app.character_name}-{app.character_realm}</div>
          <div className="text-xs text-gray-500">{app.region}</div>
        </div>
      ),
      csvValue: (app) => `${app.character_name}-${app.character_realm} (${app.region})`,
    },
    ...columns,
    {
      key: 'hours_per_week',
      header: 'Hours/Week',
      sortable: true,
      render: (app) => <span className="text-gray-300">{app.hours_per_week}h</span>,
    },
    {
      key: 'status',
      header: 'Status',
      sortable: true,
      render: (app) => (
        <StatusBadge kind="application" status={app.status} />
      ),
    },
    {
      key: 'created_at',
      header: 'Date',
      sortable: true,
      render: (app) => <span className="text-gray-400 text-xs">{formatDateTime(app.created_at)}</span>,
    },
  ]

  // The first answer counts, and the API takes no other
  const isAnswered = selected?.status === 'approved' || selected?.status === 'rejected'
  const buttons = 'text-sm px-3 py-1.5 rounded text-white transition-colors disabled:opacity-50'
  const footer = selected && (
    <div className="space-y-3">
      {!isAnswered && (
        <div>
          <label htmlFor="admin-notes" className="block text-xs text-gray-400 mb-1">Admin Notes (optional)</label>
          <textarea
            id="admin-notes"
            aria-describedby="admin-notes-hint"
            value={adminNotes}
            onChange={(e) => setAdminNotes(e.target.value)}
            className="input w-full text-sm"
            rows={2}
            placeholder="Notes about this application..."
          />
          <p id="admin-notes-hint" className="text-xs text-gray-500 mt-1">If you reject it, the applicant reads these notes.</p>
        </div>
      )}
      <div className="flex flex-wrap gap-2">
        {!isAnswered && (
          <>
            <button type="button" onClick={() => review(true)} disabled={reviewMutation.isPending} className={`${buttons} bg-green-600 hover:bg-green-700`}>
              Approve
            </button>
            <button type="button" onClick={() => setAsksToReject(true)} disabled={reviewMutation.isPending} className={`${buttons} bg-red-600 hover:bg-red-700`}>
              Reject
            </button>
          </>
        )}
        <button
          type="button"
          onClick={() => setDeleteTarget(selected)}
          className="text-sm px-3 py-1.5 rounded border-2 border-red-500 text-red-400 hover:bg-red-500/20 transition-colors ml-auto"
        >
          Delete
        </button>
      </div>
    </div>
  )

  const written = selected ? [
    ['Experience', selected.experience_description], ...(wrote ? [wrote(selected)] : []),
    ...(selected.admin_notes ? [['Admin Notes', selected.admin_notes]] : []),
  ] : []

  return (
    <>
      <DataTable<T>
        columns={everyColumn}
        data={query.data ?? []}
        isLoading={query.isLoading}
        from={{ query, what: `the ${name} applications` }}
        searchPlaceholder={`Search ${name} applications...`}
        searchKeys={['discord_username', 'discord_id', 'character_name']}
        onRowClick={(app) => onOpen(app.id)}
        emptyMessage={`No ${name} applications`}
        emptyDescription={`No ${name} applications submitted yet`}
        isFiltered={!!status}
        exportFilename={`${name}-applications`}
      />

      <SlidePanel
        isOpen={!!openId}
        onClose={close}
        title={`${title} Application`}
        footer={footer}
        width="lg"
      >
        {!selected && (alone.isLoadingError
          ? <FailedQuery query={alone} what="this application" />
          : <p className="text-gray-400">Loading...</p>)}
        {selected && (
          <div className="space-y-6">
            {isAnswered && (
              <div className="bg-wow-dark p-3 rounded space-y-1 text-sm break-words">
                <p className="text-white">
                  <StatusBadge kind="application" status={selected.status} /> by {selected.reviewed_by_name ?? 'an admin'}{selected.reviewed_at && ` on ${formatDateTime(selected.reviewed_at)}`}
                </p>
                {/* What can still be done, and it is not here */}
                <p className="text-gray-400">
                  {selected.status === 'approved' ? 'Their role is given and taken in ' : 'They can apply again, or get the role in '}
                  {hasPermission(user, 'MANAGE_USERS') ? <Link to={ROUTES.adminPeopleUsers} className="text-wow-gold hover:underline">Users</Link> : 'Users'}.
                </p>
              </div>
            )}
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <DetailField label="Discord">
                <p className="font-medium text-white">{selected.discord_username}</p>
                <p className="text-xs text-gray-500">{selected.discord_id}</p>
              </DetailField>
              <DetailField label="Character">
                <p className="font-medium text-white">
                  {selected.character_name}-{selected.character_realm}
                </p>
                <p className="text-xs text-gray-500">{selected.region}</p>
              </DetailField>
              {selected.other && (
                <DetailField label="Asked for Both">
                  <span className="flex flex-wrap items-center gap-2">
                    <OtherLink of={name} id={selected.other.id}>Their {otherThan(name)} application</OtherLink>
                    <StatusBadge kind="application" status={selected.other.status} />
                  </span>
                </DetailField>
              )}
              <DetailField label="Hours/Week">
                <p className="text-white">{selected.hours_per_week}h</p>
              </DetailField>
              {details(selected)}
              {!isAnswered && (
                <DetailField label="Status">
                  <StatusBadge kind="application" status={selected.status} />
                </DetailField>
              )}
              <DetailField label="Applied">
                <p className="text-gray-300 text-sm">{formatDateTime(selected.created_at)}</p>
              </DetailField>
            </div>

            {written.map(([question, answer]) => (
              <div key={question}>
                <span className="text-xs text-gray-400 uppercase tracking-wider">{question}</span>
                <p className="mt-1 text-sm text-gray-300 bg-wow-dark p-3 rounded whitespace-pre-wrap">{answer}</p>
              </div>
            ))}
          </div>
        )}
      </SlidePanel>

      <ConfirmAction
        isOpen={asksToReject && selected !== null}
        onConfirm={() => {
          review(false)
          setAsksToReject(false)
        }}
        onCancel={() => setAsksToReject(false)}
        title={QUESTIONS.reject.title}
        message={QUESTIONS.reject.message.replace('{notes}', adminNotes ? WITH_NOTES : '').replace('{name}', () => selected?.discord_username ?? '')}
        confirmLabel={QUESTIONS.reject.yes}
      />

      <ConfirmAction
        isOpen={deleteTarget !== null}
        onConfirm={() => {
          if (deleteTarget) deleteMutation.mutate(deleteTarget.id)
        }}
        onCancel={() => setDeleteTarget(null)}
        title={`Delete ${title} Application`}
        message={`This will permanently delete ${deleteTarget?.discord_username ?? 'this'}'s ${name} application. This action cannot be undone.`}
        confirmLabel="Delete"
        variant="danger"
        requireConfirmText="DELETE"
        isPending={deleteMutation.isPending}
      />
    </>
  )
}

/** Opens the one of the other kind of the same person, with the filters as they are. `of`: the kind of the one where it is. */
function OtherLink({ of, id, children }: { of: Role; id: string; children: ReactNode }) {
  const to = new URLSearchParams(useLocation().search)
  if (of === 'booster') to.set('tab', 'advertisers')
  else to.delete('tab')
  to.set('application', id)
  // The row where it is opens its own
  return <Link to={{ search: to.toString() }} replace onClick={(event) => event.stopPropagation()} className="text-xs text-wow-gold hover:underline">{children}</Link>
}

function DetailField({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="min-w-0 break-words">
      <span className="text-xs text-gray-400 uppercase tracking-wider">{label}</span>
      <div className="mt-1">{children}</div>
    </div>
  )
}
