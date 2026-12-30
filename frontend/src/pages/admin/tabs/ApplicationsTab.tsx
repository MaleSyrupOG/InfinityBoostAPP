import PageTitle from '../../../components/PageTitle'
import { formatDateTime } from '../../../utils/format'
import { useState, useMemo } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useAuth } from '../../../context/AuthContext'
import { useAsked } from '../../../hooks/useAsked'
import { hasRole } from '../../../services/api/auth'
import {
  boosterApplicationsApi,
  advertiserApplicationsApi,
  BoosterApplication,
  AdvertiserApplication,
  BoosterApplicationStats,
  AdvertiserApplicationStats, categoryName,
} from '../../../services/api'
import { DataTable, type Column, SlidePanel, ConfirmAction, useToast } from '../../../components/admin/shared'
import StatusBadge from '../../../components/ui/StatusBadge'
import { apiReason } from '../../../utils/apiError'
import { stateOf } from '../../../utils/status'

const STATUS_OPTIONS = ['pending', 'reviewing', 'approved', 'rejected'] as const

function StatCard({ value, label, color }: { value: number; label: string; color: string }) {
  return (
    <div className="card p-4 sm:p-6">
      <div className={`text-lg sm:text-2xl font-bold ${color}`}>{value}</div>
      <div className="text-gray-400 text-xs sm:text-sm">{label}</div>
    </div>
  )
}

function StatsSkeleton() {
  return (
    <div className="grid grid-cols-2 md:grid-cols-5 gap-3 sm:gap-4">
      {Array.from({ length: 5 }).map((_, i) => (
        <div key={i} className="card p-4 sm:p-6">
          <div className="h-7 w-12 bg-wow-accent/50 animate-pulse rounded mb-1" />
          <div className="h-4 w-16 bg-wow-accent/30 animate-pulse rounded" />
        </div>
      ))}
    </div>
  )
}

function StatsRow({ stats, totalColor }: { stats: BoosterApplicationStats | AdvertiserApplicationStats; totalColor: string }) {
  return (
    <div className="grid grid-cols-2 md:grid-cols-5 gap-3 sm:gap-4">
      <StatCard value={stats.pending} label="Pending" color="text-yellow-400" />
      <StatCard value={stats.reviewing} label="Reviewing" color="text-blue-400" />
      <StatCard value={stats.approved} label="Approved" color="text-green-400" />
      <StatCard value={stats.rejected} label="Rejected" color="text-red-400" />
      <StatCard value={stats.total} label="Total" color={totalColor} />
    </div>
  )
}

export default function ApplicationsTab() {
  const { user, isAuthenticated } = useAuth()
  const queryClient = useQueryClient()
  const { addToast } = useToast()

  // In the address: Command Center and Discord open the ones that wait
  const { filters: { boosters: boosterStatusFilter, advertisers: advertiserStatusFilter }, ask } = useAsked('boosters', 'advertisers')

  // Booster application state
  const [selectedBoosterApp, setSelectedBoosterApp] = useState<BoosterApplication | null>(null)
  const [deleteBoosterTarget, setDeleteBoosterTarget] = useState<BoosterApplication | null>(null)
  const [boosterAdminNotes, setBoosterAdminNotes] = useState('')

  // Advertiser application state
  const [selectedAdvertiserApp, setSelectedAdvertiserApp] = useState<AdvertiserApplication | null>(null)
  const [deleteAdvertiserTarget, setDeleteAdvertiserTarget] = useState<AdvertiserApplication | null>(null)
  const [advertiserAdminNotes, setAdvertiserAdminNotes] = useState('')

  const enabled = isAuthenticated && hasRole(user, 'admin')

  // -- Queries --
  const boosterAppsQuery = useQuery({
    queryKey: ['admin-applications', boosterStatusFilter],
    queryFn: () => boosterApplicationsApi.list(boosterStatusFilter || undefined),
    enabled,
  })
  const { data: boosterAppsData, isLoading: boosterAppsLoading } = boosterAppsQuery

  const { data: boosterStatsData, isLoading: boosterStatsLoading } = useQuery({
    queryKey: ['admin-application-stats'],
    queryFn: () => boosterApplicationsApi.getStats(),
    enabled,
  })

  const advertiserAppsQuery = useQuery({
    queryKey: ['admin-advertiser-applications', advertiserStatusFilter],
    queryFn: () => advertiserApplicationsApi.list(advertiserStatusFilter || undefined),
    enabled,
  })
  const { data: advertiserAppsData, isLoading: advertiserAppsLoading } = advertiserAppsQuery

  const { data: advertiserStatsData, isLoading: advertiserStatsLoading } = useQuery({
    queryKey: ['admin-advertiser-application-stats'],
    queryFn: () => advertiserApplicationsApi.getStats(),
    enabled,
  })

  // -- Booster mutations --
  const reviewBoosterMutation = useMutation({
    mutationFn: ({ id, data }: { id: string; data: { approved: boolean; admin_notes?: string } }) =>
      boosterApplicationsApi.review(id, data),
    onSuccess: (_data, variables) => {
      queryClient.invalidateQueries({ queryKey: ['admin-applications'] })
      queryClient.invalidateQueries({ queryKey: ['admin-application-stats'] })
      setSelectedBoosterApp(null)
      setBoosterAdminNotes('')
      addToast({
        type: 'success',
        title: variables.data.approved ? 'Application approved' : 'Application rejected',
        message: variables.data.approved
          ? 'Booster application has been approved.'
          : 'Booster application has been rejected.',
      })
    },
    onError: (error) => {
      addToast({ type: 'error', title: 'Review failed', message: apiReason(error, 'Could not review application. Try again.') })
    },
  })

  const deleteBoosterMutation = useMutation({
    mutationFn: (id: string) => boosterApplicationsApi.delete(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-applications'] })
      queryClient.invalidateQueries({ queryKey: ['admin-application-stats'] })
      setDeleteBoosterTarget(null)
      setSelectedBoosterApp(null)
      addToast({ type: 'success', title: 'Application deleted', message: 'Booster application has been removed.' })
    },
    onError: () => {
      addToast({ type: 'error', title: 'Delete failed', message: 'Could not delete application. Try again.' })
    },
  })

  // -- Advertiser mutations --
  const reviewAdvertiserMutation = useMutation({
    mutationFn: ({ id, data }: { id: string; data: { approved: boolean; admin_notes?: string } }) =>
      advertiserApplicationsApi.review(id, data),
    onSuccess: (_data, variables) => {
      queryClient.invalidateQueries({ queryKey: ['admin-advertiser-applications'] })
      queryClient.invalidateQueries({ queryKey: ['admin-advertiser-application-stats'] })
      setSelectedAdvertiserApp(null)
      setAdvertiserAdminNotes('')
      addToast({
        type: 'success',
        title: variables.data.approved ? 'Application approved' : 'Application rejected',
        message: variables.data.approved
          ? 'Advertiser application has been approved.'
          : 'Advertiser application has been rejected.',
      })
    },
    onError: (error) => {
      addToast({ type: 'error', title: 'Review failed', message: apiReason(error, 'Could not review application. Try again.') })
    },
  })

  const deleteAdvertiserMutation = useMutation({
    mutationFn: (id: string) => advertiserApplicationsApi.delete(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-advertiser-applications'] })
      queryClient.invalidateQueries({ queryKey: ['admin-advertiser-application-stats'] })
      setDeleteAdvertiserTarget(null)
      setSelectedAdvertiserApp(null)
      addToast({ type: 'success', title: 'Application deleted', message: 'Advertiser application has been removed.' })
    },
    onError: () => {
      addToast({ type: 'error', title: 'Delete failed', message: 'Could not delete application. Try again.' })
    },
  })

  // -- Booster columns --
  const boosterColumns: Column<BoosterApplication>[] = useMemo(
    () => [
      {
        key: 'discord_username',
        header: 'Discord',
        sortable: true,
        render: (app) => (
          <div>
            <div className="font-medium text-white">{app.discord_username}</div>
            <div className="text-xs text-gray-500">{app.discord_id}</div>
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
    ],
    [],
  )

  // -- Advertiser columns --
  const advertiserColumns: Column<AdvertiserApplication>[] = useMemo(
    () => [
      {
        key: 'discord_username',
        header: 'Discord',
        sortable: true,
        render: (app) => (
          <div>
            <div className="font-medium text-white">{app.discord_username}</div>
            <div className="text-xs text-gray-500">{app.discord_id}</div>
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
      {
        key: 'experience_level',
        header: 'Experience',
        sortable: true,
        render: (app) => (
          <span className="text-xs bg-wow-accent px-2 py-0.5 rounded capitalize">
            {app.experience_level.replace('_', ' ')}
          </span>
        ),
      },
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
    ],
    [],
  )

  const boosterApps: BoosterApplication[] = boosterAppsData || []
  const advertiserApps: AdvertiserApplication[] = advertiserAppsData || []

  // -- Panel footers --
  const boosterPanelFooter = selectedBoosterApp && (
    <div className="space-y-3">
      <div>
        <label htmlFor="booster-notes" className="block text-xs text-gray-400 mb-1">Admin Notes (optional)</label>
        <textarea
          id="booster-notes"
          aria-describedby="booster-notes-hint"
          value={boosterAdminNotes}
          onChange={(e) => setBoosterAdminNotes(e.target.value)}
          className="input w-full text-sm"
          rows={2}
          placeholder="Notes about this application..."
        />
        <p id="booster-notes-hint" className="text-xs text-gray-500 mt-1">If you reject it, the applicant reads these notes.</p>
      </div>
      <div className="flex flex-wrap gap-2">
        {selectedBoosterApp.status !== 'approved' && (
          <button
            type="button"
            onClick={() =>
              reviewBoosterMutation.mutate({
                id: selectedBoosterApp.id,
                data: { approved: true, admin_notes: boosterAdminNotes || undefined },
              })
            }
            disabled={reviewBoosterMutation.isPending}
            className="text-sm px-3 py-1.5 rounded bg-green-600 hover:bg-green-700 text-white transition-colors disabled:opacity-50"
          >
            Approve
          </button>
        )}
        {selectedBoosterApp.status !== 'rejected' && (
          <button
            type="button"
            onClick={() =>
              reviewBoosterMutation.mutate({
                id: selectedBoosterApp.id,
                data: { approved: false, admin_notes: boosterAdminNotes || undefined },
              })
            }
            disabled={reviewBoosterMutation.isPending}
            className="text-sm px-3 py-1.5 rounded bg-red-600 hover:bg-red-700 text-white transition-colors disabled:opacity-50"
          >
            Reject
          </button>
        )}
        <button
          type="button"
          onClick={() => setDeleteBoosterTarget(selectedBoosterApp)}
          className="text-sm px-3 py-1.5 rounded border-2 border-red-500 text-red-400 hover:bg-red-500/20 transition-colors ml-auto"
        >
          Delete
        </button>
      </div>
    </div>
  )

  const advertiserPanelFooter = selectedAdvertiserApp && (
    <div className="space-y-3">
      <div>
        <label htmlFor="advertiser-notes" className="block text-xs text-gray-400 mb-1">Admin Notes (optional)</label>
        <textarea
          id="advertiser-notes"
          aria-describedby="advertiser-notes-hint"
          value={advertiserAdminNotes}
          onChange={(e) => setAdvertiserAdminNotes(e.target.value)}
          className="input w-full text-sm"
          rows={2}
          placeholder="Notes about this application..."
        />
        <p id="advertiser-notes-hint" className="text-xs text-gray-500 mt-1">If you reject it, the applicant reads these notes.</p>
      </div>
      <div className="flex flex-wrap gap-2">
        {selectedAdvertiserApp.status !== 'approved' && (
          <button
            type="button"
            onClick={() =>
              reviewAdvertiserMutation.mutate({
                id: selectedAdvertiserApp.id,
                data: { approved: true, admin_notes: advertiserAdminNotes || undefined },
              })
            }
            disabled={reviewAdvertiserMutation.isPending}
            className="text-sm px-3 py-1.5 rounded bg-green-600 hover:bg-green-700 text-white transition-colors disabled:opacity-50"
          >
            Approve
          </button>
        )}
        {selectedAdvertiserApp.status !== 'rejected' && (
          <button
            type="button"
            onClick={() =>
              reviewAdvertiserMutation.mutate({
                id: selectedAdvertiserApp.id,
                data: { approved: false, admin_notes: advertiserAdminNotes || undefined },
              })
            }
            disabled={reviewAdvertiserMutation.isPending}
            className="text-sm px-3 py-1.5 rounded bg-red-600 hover:bg-red-700 text-white transition-colors disabled:opacity-50"
          >
            Reject
          </button>
        )}
        <button
          type="button"
          onClick={() => setDeleteAdvertiserTarget(selectedAdvertiserApp)}
          className="text-sm px-3 py-1.5 rounded border-2 border-red-500 text-red-400 hover:bg-red-500/20 transition-colors ml-auto"
        >
          Delete
        </button>
      </div>
    </div>
  )

  return (
    <>
      <div className="space-y-4 sm:space-y-6">
        <PageTitle />

        {/* Booster Application Stats */}
        {boosterStatsLoading ? (
          <StatsSkeleton />
        ) : boosterStatsData?.data ? (
          <StatsRow stats={boosterStatsData.data} totalColor="text-wow-gold" />
        ) : null}

        {/* Booster Applications Table */}
        <div className="card p-4 sm:p-6">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
            <h2 className="text-lg sm:text-xl font-bold">Booster Applications</h2>
            <select
              value={boosterStatusFilter}
              onChange={(e) => ask({ boosters: e.target.value })}
              className="select text-sm w-full sm:w-40"
            >
              <option value="">All Statuses</option>
              {STATUS_OPTIONS.map((s) => (
                <option key={s} value={s}>
                  {stateOf('application', s).label}
                </option>
              ))}
            </select>
          </div>

          <DataTable<BoosterApplication>
            columns={boosterColumns}
            data={boosterApps}
            isLoading={boosterAppsLoading}
            from={{ query: boosterAppsQuery, what: 'the booster applications' }}
            searchPlaceholder="Search booster applications..."
            searchKeys={['discord_username', 'discord_id', 'character_name']}
            onRowClick={(app) => {
              setSelectedBoosterApp(app)
              setBoosterAdminNotes(app.admin_notes || '')
            }}
            emptyMessage="No booster applications"
            emptyDescription={boosterStatusFilter ? 'No applications match the selected status' : 'No booster applications submitted yet'}
            exportFilename="booster-applications"
          />
        </div>

        {/* Advertiser Application Stats */}
        {advertiserStatsLoading ? (
          <StatsSkeleton />
        ) : advertiserStatsData?.data ? (
          <StatsRow stats={advertiserStatsData.data} totalColor="text-purple-400" />
        ) : null}

        {/* Advertiser Applications Table */}
        <div className="card p-4 sm:p-6">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
            <h2 className="text-lg sm:text-xl font-bold">Advertiser Applications</h2>
            <select
              value={advertiserStatusFilter}
              onChange={(e) => ask({ advertisers: e.target.value })}
              className="select text-sm w-full sm:w-40"
            >
              <option value="">All Statuses</option>
              {STATUS_OPTIONS.map((s) => (
                <option key={s} value={s}>
                  {stateOf('application', s).label}
                </option>
              ))}
            </select>
          </div>

          <DataTable<AdvertiserApplication>
            columns={advertiserColumns}
            data={advertiserApps}
            isLoading={advertiserAppsLoading}
            from={{ query: advertiserAppsQuery, what: 'the advertiser applications' }}
            searchPlaceholder="Search advertiser applications..."
            searchKeys={['discord_username', 'discord_id', 'character_name']}
            onRowClick={(app) => {
              setSelectedAdvertiserApp(app)
              setAdvertiserAdminNotes(app.admin_notes || '')
            }}
            emptyMessage="No advertiser applications"
            emptyDescription={advertiserStatusFilter ? 'No applications match the selected status' : 'No advertiser applications submitted yet'}
            exportFilename="advertiser-applications"
          />
        </div>
      </div>

      {/* Booster Application Detail Panel */}
      <SlidePanel
        isOpen={selectedBoosterApp !== null}
        onClose={() => {
          setSelectedBoosterApp(null)
          setBoosterAdminNotes('')
        }}
        title="Booster Application"
        footer={boosterPanelFooter}
        width="lg"
      >
        {selectedBoosterApp && (
          <div className="space-y-6">
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <DetailField label="Discord">
                <p className="font-medium text-white">{selectedBoosterApp.discord_username}</p>
                <p className="text-xs text-gray-500">{selectedBoosterApp.discord_id}</p>
              </DetailField>
              <DetailField label="Character">
                <p className="font-medium text-white">
                  {selectedBoosterApp.character_name}-{selectedBoosterApp.character_realm}
                </p>
                <p className="text-xs text-gray-500">{selectedBoosterApp.region}</p>
              </DetailField>
              <DetailField label="Hours/Week">
                <p className="text-white">{selectedBoosterApp.hours_per_week}h</p>
              </DetailField>
              <DetailField label="Payout Preference">
                <p className="text-white capitalize">{selectedBoosterApp.payment_preference}</p>
              </DetailField>
              <DetailField label="Specialties">
                <div className="flex flex-wrap gap-1 mt-1">
                  {selectedBoosterApp.specialties.map((s) => (
                    <span key={s} className="text-xs bg-wow-accent px-2 py-1 rounded">
                      {categoryName(s)}
                    </span>
                  ))}
                </div>
              </DetailField>
              <DetailField label="Status">
                <StatusBadge kind="application" status={selectedBoosterApp.status} />
              </DetailField>
              {selectedBoosterApp.raiderio_url && (
                <DetailField label="Raider.io">
                  <a
                    href={selectedBoosterApp.raiderio_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-blue-400 hover:underline break-all text-sm"
                  >
                    {selectedBoosterApp.raiderio_url}
                  </a>
                </DetailField>
              )}
              {selectedBoosterApp.warcraftlogs_url && (
                <DetailField label="Warcraftlogs">
                  <a
                    href={selectedBoosterApp.warcraftlogs_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-blue-400 hover:underline break-all text-sm"
                  >
                    {selectedBoosterApp.warcraftlogs_url}
                  </a>
                </DetailField>
              )}
              <DetailField label="Applied">
                <p className="text-gray-300 text-sm">{formatDateTime(selectedBoosterApp.created_at)}</p>
              </DetailField>
            </div>

            <div>
              <span className="text-xs text-gray-400 uppercase tracking-wider">Experience</span>
              <p className="mt-1 text-sm text-gray-300 bg-wow-dark p-3 rounded whitespace-pre-wrap">
                {selectedBoosterApp.experience_description}
              </p>
            </div>

            {selectedBoosterApp.admin_notes && (
              <div>
                <span className="text-xs text-gray-400 uppercase tracking-wider">Previous Admin Notes</span>
                <p className="mt-1 text-sm text-gray-300 bg-wow-dark p-3 rounded whitespace-pre-wrap">
                  {selectedBoosterApp.admin_notes}
                </p>
              </div>
            )}
          </div>
        )}
      </SlidePanel>

      {/* Advertiser Application Detail Panel */}
      <SlidePanel
        isOpen={selectedAdvertiserApp !== null}
        onClose={() => {
          setSelectedAdvertiserApp(null)
          setAdvertiserAdminNotes('')
        }}
        title="Advertiser Application"
        footer={advertiserPanelFooter}
        width="lg"
      >
        {selectedAdvertiserApp && (
          <div className="space-y-6">
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <DetailField label="Discord">
                <p className="font-medium text-white">{selectedAdvertiserApp.discord_username}</p>
                <p className="text-xs text-gray-500">{selectedAdvertiserApp.discord_id}</p>
              </DetailField>
              <DetailField label="Character">
                <p className="font-medium text-white">
                  {selectedAdvertiserApp.character_name}-{selectedAdvertiserApp.character_realm}
                </p>
                <p className="text-xs text-gray-500">{selectedAdvertiserApp.region}</p>
              </DetailField>
              <DetailField label="Experience Level">
                <span className="text-xs bg-wow-accent px-2 py-1 rounded capitalize">
                  {selectedAdvertiserApp.experience_level.replace('_', ' ')}
                </span>
              </DetailField>
              <DetailField label="Availability">
                <p className="text-white">{selectedAdvertiserApp.availability} hours/week</p>
              </DetailField>
              <DetailField label="Languages">
                <div className="flex flex-wrap gap-1 mt-1">
                  {selectedAdvertiserApp.languages.map((lang) => (
                    <span key={lang} className="text-xs bg-blue-600/30 px-2 py-1 rounded">
                      {lang}
                    </span>
                  ))}
                </div>
              </DetailField>
              <DetailField label="Status">
                <StatusBadge kind="application" status={selectedAdvertiserApp.status} />
              </DetailField>
              {selectedAdvertiserApp.previous_communities && (
                <DetailField label="Previous Communities">
                  <p className="text-sm text-gray-300">{selectedAdvertiserApp.previous_communities}</p>
                </DetailField>
              )}
              <DetailField label="Applied">
                <p className="text-gray-300 text-sm">{formatDateTime(selectedAdvertiserApp.created_at)}</p>
              </DetailField>
            </div>

            <div>
              <span className="text-xs text-gray-400 uppercase tracking-wider">Why do they want to join?</span>
              <p className="mt-1 text-sm text-gray-300 bg-wow-dark p-3 rounded whitespace-pre-wrap">
                {selectedAdvertiserApp.why_join}
              </p>
            </div>

            {selectedAdvertiserApp.admin_notes && (
              <div>
                <span className="text-xs text-gray-400 uppercase tracking-wider">Previous Admin Notes</span>
                <p className="mt-1 text-sm text-gray-300 bg-wow-dark p-3 rounded whitespace-pre-wrap">
                  {selectedAdvertiserApp.admin_notes}
                </p>
              </div>
            )}
          </div>
        )}
      </SlidePanel>

      {/* Booster Delete Confirmation */}
      <ConfirmAction
        isOpen={deleteBoosterTarget !== null}
        onConfirm={() => {
          if (deleteBoosterTarget) deleteBoosterMutation.mutate(deleteBoosterTarget.id)
        }}
        onCancel={() => setDeleteBoosterTarget(null)}
        title="Delete Booster Application"
        message={`This will permanently delete ${deleteBoosterTarget?.discord_username ?? 'this'}'s booster application. This action cannot be undone.`}
        confirmLabel="Delete"
        variant="danger"
        requireConfirmText="DELETE"
        isPending={deleteBoosterMutation.isPending}
      />

      {/* Advertiser Delete Confirmation */}
      <ConfirmAction
        isOpen={deleteAdvertiserTarget !== null}
        onConfirm={() => {
          if (deleteAdvertiserTarget) deleteAdvertiserMutation.mutate(deleteAdvertiserTarget.id)
        }}
        onCancel={() => setDeleteAdvertiserTarget(null)}
        title="Delete Advertiser Application"
        message={`This will permanently delete ${deleteAdvertiserTarget?.discord_username ?? 'this'}'s advertiser application. This action cannot be undone.`}
        confirmLabel="Delete"
        variant="danger"
        requireConfirmText="DELETE"
        isPending={deleteAdvertiserMutation.isPending}
      />
    </>
  )
}

function DetailField({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <span className="text-xs text-gray-400 uppercase tracking-wider">{label}</span>
      <div className="mt-1">{children}</div>
    </div>
  )
}
