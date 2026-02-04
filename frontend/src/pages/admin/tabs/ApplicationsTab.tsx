import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useAuth } from '../../../context/AuthContext'
import { boosterApplicationsApi, advertiserApplicationsApi, BoosterApplication, AdvertiserApplication } from '../../../services/api'

const formatDate = (dateString: string) =>
  new Date(dateString).toLocaleDateString('en-US', {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })

export default function ApplicationsTab() {
  const { user, isAuthenticated } = useAuth()
  const queryClient = useQueryClient()
  const [applicationStatusFilter, setApplicationStatusFilter] = useState<string>('')
  const [reviewingApplication, setReviewingApplication] = useState<BoosterApplication | null>(null)
  const [advertiserApplicationStatusFilter, setAdvertiserApplicationStatusFilter] = useState<string>('')
  const [reviewingAdvertiserApplication, setReviewingAdvertiserApplication] = useState<AdvertiserApplication | null>(null)

  const { data: applicationsData, isLoading: applicationsLoading } = useQuery({
    queryKey: ['admin-applications', applicationStatusFilter],
    queryFn: () => boosterApplicationsApi.list(applicationStatusFilter || undefined),
    enabled: isAuthenticated && user?.role === 'admin',
  })

  const { data: applicationStatsData } = useQuery({
    queryKey: ['admin-application-stats'],
    queryFn: () => boosterApplicationsApi.getStats(),
    enabled: isAuthenticated && user?.role === 'admin',
  })

  const { data: advertiserApplicationsData, isLoading: advertiserApplicationsLoading } = useQuery({
    queryKey: ['admin-advertiser-applications', advertiserApplicationStatusFilter],
    queryFn: () => advertiserApplicationsApi.list(advertiserApplicationStatusFilter || undefined),
    enabled: isAuthenticated && user?.role === 'admin',
  })

  const { data: advertiserApplicationStatsData } = useQuery({
    queryKey: ['admin-advertiser-application-stats'],
    queryFn: () => advertiserApplicationsApi.getStats(),
    enabled: isAuthenticated && user?.role === 'admin',
  })

  const reviewApplicationMutation = useMutation({
    mutationFn: ({ id, data }: { id: string; data: { approved: boolean; admin_notes?: string } }) =>
      boosterApplicationsApi.review(id, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-applications'] })
      queryClient.invalidateQueries({ queryKey: ['admin-application-stats'] })
      setReviewingApplication(null)
    },
  })

  const deleteApplicationMutation = useMutation({
    mutationFn: (id: string) => boosterApplicationsApi.delete(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-applications'] })
      queryClient.invalidateQueries({ queryKey: ['admin-application-stats'] })
    },
  })

  const reviewAdvertiserApplicationMutation = useMutation({
    mutationFn: ({ id, data }: { id: string; data: { approved: boolean; admin_notes?: string } }) =>
      advertiserApplicationsApi.review(id, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-advertiser-applications'] })
      queryClient.invalidateQueries({ queryKey: ['admin-advertiser-application-stats'] })
      setReviewingAdvertiserApplication(null)
    },
  })

  const deleteAdvertiserApplicationMutation = useMutation({
    mutationFn: (id: string) => advertiserApplicationsApi.delete(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-advertiser-applications'] })
      queryClient.invalidateQueries({ queryKey: ['admin-advertiser-application-stats'] })
    },
  })

  return (
    <>
      <div className="space-y-4 sm:space-y-6">
        {/* Application Stats */}
        {applicationStatsData?.data && (
          <div className="grid grid-cols-2 md:grid-cols-5 gap-3 sm:gap-4">
            <div className="card p-4 sm:p-6">
              <div className="text-lg sm:text-2xl font-bold text-yellow-400">{applicationStatsData.data.pending || 0}</div>
              <div className="text-gray-400 text-xs sm:text-sm">Pending</div>
            </div>
            <div className="card p-4 sm:p-6">
              <div className="text-lg sm:text-2xl font-bold text-blue-400">{applicationStatsData.data.reviewing || 0}</div>
              <div className="text-gray-400 text-xs sm:text-sm">Reviewing</div>
            </div>
            <div className="card p-4 sm:p-6">
              <div className="text-lg sm:text-2xl font-bold text-green-400">{applicationStatsData.data.approved || 0}</div>
              <div className="text-gray-400 text-xs sm:text-sm">Approved</div>
            </div>
            <div className="card p-4 sm:p-6">
              <div className="text-lg sm:text-2xl font-bold text-red-400">{applicationStatsData.data.rejected || 0}</div>
              <div className="text-gray-400 text-xs sm:text-sm">Rejected</div>
            </div>
            <div className="card p-4 sm:p-6">
              <div className="text-lg sm:text-2xl font-bold text-wow-gold">{applicationStatsData.data.total || 0}</div>
              <div className="text-gray-400 text-xs sm:text-sm">Total</div>
            </div>
          </div>
        )}

        {/* Booster Applications List */}
        <div className="card p-4 sm:p-6">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
            <h2 className="text-lg sm:text-xl font-bold">Booster Applications</h2>
            <select value={applicationStatusFilter} onChange={(e) => setApplicationStatusFilter(e.target.value)} className="select w-full sm:w-40">
              <option value="">All Status</option>
              <option value="pending">Pending</option>
              <option value="reviewing">Reviewing</option>
              <option value="approved">Approved</option>
              <option value="rejected">Rejected</option>
            </select>
          </div>

          {applicationsLoading ? (
            <div className="text-center py-8 text-gray-400">Loading...</div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead>
                  <tr className="text-left text-gray-400 border-b border-gray-700">
                    <th className="pb-3 pr-4">Discord</th>
                    <th className="pb-3 pr-4">Character</th>
                    <th className="pb-3 pr-4">Specialties</th>
                    <th className="pb-3 pr-4">Hours/Week</th>
                    <th className="pb-3 pr-4">Status</th>
                    <th className="pb-3 pr-4">Date</th>
                    <th className="pb-3">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {(applicationsData?.data || []).map((app: BoosterApplication) => (
                    <tr key={app.id} className="border-b border-gray-800">
                      <td className="py-4 pr-4">
                        <div className="font-medium">{app.discord_username}</div>
                        <div className="text-xs text-gray-500">{app.discord_id}</div>
                      </td>
                      <td className="py-4 pr-4">
                        <div>{app.character_name}-{app.character_realm}</div>
                        <div className="text-xs text-gray-500">{app.region}</div>
                      </td>
                      <td className="py-4 pr-4">
                        <div className="flex flex-wrap gap-1">
                          {app.specialties.slice(0, 2).map((s) => (
                            <span key={s} className="text-xs bg-wow-accent px-2 py-1 rounded">{s.replace('_', ' ')}</span>
                          ))}
                          {app.specialties.length > 2 && <span className="text-xs text-gray-400">+{app.specialties.length - 2}</span>}
                        </div>
                      </td>
                      <td className="py-4 pr-4">{app.hours_per_week}h</td>
                      <td className="py-4 pr-4">
                        <span className={`px-2 py-1 rounded text-xs ${
                          app.status === 'pending' ? 'bg-yellow-400/20 text-yellow-400' :
                          app.status === 'reviewing' ? 'bg-blue-400/20 text-blue-400' :
                          app.status === 'approved' ? 'bg-green-400/20 text-green-400' :
                          'bg-red-400/20 text-red-400'
                        }`}>{app.status}</span>
                      </td>
                      <td className="py-4 pr-4 text-sm text-gray-400">{formatDate(app.created_at)}</td>
                      <td className="py-4">
                        <div className="flex gap-2">
                          <button onClick={() => setReviewingApplication(app)} className="text-xs bg-blue-600 hover:bg-blue-700 px-3 py-1 rounded">Review</button>
                          <button onClick={() => { if (confirm('Delete this application? This cannot be undone.')) deleteApplicationMutation.mutate(app.id) }} disabled={deleteApplicationMutation.isPending} className="text-xs bg-red-600 hover:bg-red-700 px-3 py-1 rounded disabled:opacity-50">Delete</button>
                        </div>
                      </td>
                    </tr>
                  ))}
                  {(!applicationsData?.data || applicationsData.data.length === 0) && (
                    <tr><td colSpan={7} className="py-8 text-center text-gray-400">No applications found</td></tr>
                  )}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* Advertiser Application Stats */}
        {advertiserApplicationStatsData?.data && (
          <div className="grid grid-cols-2 md:grid-cols-5 gap-3 sm:gap-4">
            <div className="card p-4 sm:p-6">
              <div className="text-lg sm:text-2xl font-bold text-yellow-400">{advertiserApplicationStatsData.data.pending || 0}</div>
              <div className="text-gray-400 text-xs sm:text-sm">Pending</div>
            </div>
            <div className="card p-4 sm:p-6">
              <div className="text-lg sm:text-2xl font-bold text-blue-400">{advertiserApplicationStatsData.data.reviewing || 0}</div>
              <div className="text-gray-400 text-xs sm:text-sm">Reviewing</div>
            </div>
            <div className="card p-4 sm:p-6">
              <div className="text-lg sm:text-2xl font-bold text-green-400">{advertiserApplicationStatsData.data.approved || 0}</div>
              <div className="text-gray-400 text-xs sm:text-sm">Approved</div>
            </div>
            <div className="card p-4 sm:p-6">
              <div className="text-lg sm:text-2xl font-bold text-red-400">{advertiserApplicationStatsData.data.rejected || 0}</div>
              <div className="text-gray-400 text-xs sm:text-sm">Rejected</div>
            </div>
            <div className="card p-4 sm:p-6">
              <div className="text-lg sm:text-2xl font-bold text-purple-400">{advertiserApplicationStatsData.data.total || 0}</div>
              <div className="text-gray-400 text-xs sm:text-sm">Total</div>
            </div>
          </div>
        )}

        {/* Advertiser Applications List */}
        <div className="card p-4 sm:p-6">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
            <h2 className="text-lg sm:text-xl font-bold">Advertiser Applications</h2>
            <select value={advertiserApplicationStatusFilter} onChange={(e) => setAdvertiserApplicationStatusFilter(e.target.value)} className="select w-full sm:w-40">
              <option value="">All Status</option>
              <option value="pending">Pending</option>
              <option value="reviewing">Reviewing</option>
              <option value="approved">Approved</option>
              <option value="rejected">Rejected</option>
            </select>
          </div>

          {advertiserApplicationsLoading ? (
            <div className="text-center py-8 text-gray-400">Loading...</div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead>
                  <tr className="text-left text-gray-400 border-b border-gray-700">
                    <th className="pb-3 pr-4">Discord</th>
                    <th className="pb-3 pr-4">Character</th>
                    <th className="pb-3 pr-4">Experience</th>
                    <th className="pb-3 pr-4">Languages</th>
                    <th className="pb-3 pr-4">Status</th>
                    <th className="pb-3 pr-4">Date</th>
                    <th className="pb-3">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {(advertiserApplicationsData?.data || []).map((app: AdvertiserApplication) => (
                    <tr key={app.id} className="border-b border-gray-800">
                      <td className="py-4 pr-4">
                        <div className="font-medium">{app.discord_username}</div>
                        <div className="text-xs text-gray-500">{app.discord_id}</div>
                      </td>
                      <td className="py-4 pr-4">
                        <div>{app.character_name}-{app.character_realm}</div>
                        <div className="text-xs text-gray-500">{app.region}</div>
                      </td>
                      <td className="py-4 pr-4">
                        <span className="text-xs bg-wow-accent px-2 py-1 rounded capitalize">{app.experience_level.replace('_', ' ')}</span>
                      </td>
                      <td className="py-4 pr-4">
                        <div className="flex flex-wrap gap-1">
                          {app.languages.slice(0, 2).map((lang) => (
                            <span key={lang} className="text-xs bg-blue-600/30 px-2 py-1 rounded">{lang}</span>
                          ))}
                          {app.languages.length > 2 && <span className="text-xs text-gray-400">+{app.languages.length - 2}</span>}
                        </div>
                      </td>
                      <td className="py-4 pr-4">
                        <span className={`px-2 py-1 rounded text-xs ${
                          app.status === 'pending' ? 'bg-yellow-400/20 text-yellow-400' :
                          app.status === 'reviewing' ? 'bg-blue-400/20 text-blue-400' :
                          app.status === 'approved' ? 'bg-green-400/20 text-green-400' :
                          'bg-red-400/20 text-red-400'
                        }`}>{app.status}</span>
                      </td>
                      <td className="py-4 pr-4 text-sm text-gray-400">{formatDate(app.created_at)}</td>
                      <td className="py-4">
                        <div className="flex gap-2">
                          <button onClick={() => setReviewingAdvertiserApplication(app)} className="text-xs bg-blue-600 hover:bg-blue-700 px-3 py-1 rounded">Review</button>
                          <button onClick={() => { if (confirm('Delete this application? This cannot be undone.')) deleteAdvertiserApplicationMutation.mutate(app.id) }} disabled={deleteAdvertiserApplicationMutation.isPending} className="text-xs bg-red-600 hover:bg-red-700 px-3 py-1 rounded disabled:opacity-50">Delete</button>
                        </div>
                      </td>
                    </tr>
                  ))}
                  {(!advertiserApplicationsData?.data || advertiserApplicationsData.data.length === 0) && (
                    <tr><td colSpan={7} className="py-8 text-center text-gray-400">No advertiser applications found</td></tr>
                  )}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      {/* Booster Application Review Modal */}
      {reviewingApplication && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
          <div className="bg-wow-card rounded-lg p-6 max-w-2xl w-full max-h-[90vh] overflow-y-auto">
            <h2 className="text-xl font-bold mb-4">Review Application</h2>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mb-6">
              <div className="space-y-3">
                <div><span className="text-gray-400 text-sm">Discord</span><p className="font-medium">{reviewingApplication.discord_username}</p><p className="text-xs text-gray-500">{reviewingApplication.discord_id}</p></div>
                <div><span className="text-gray-400 text-sm">Character</span><p className="font-medium">{reviewingApplication.character_name}-{reviewingApplication.character_realm}</p><p className="text-xs text-gray-500">{reviewingApplication.region}</p></div>
                <div><span className="text-gray-400 text-sm">Hours/Week</span><p className="font-medium">{reviewingApplication.hours_per_week}h</p></div>
                <div><span className="text-gray-400 text-sm">Payment Preference</span><p className="font-medium capitalize">{reviewingApplication.payment_preference}</p></div>
              </div>
              <div className="space-y-3">
                <div><span className="text-gray-400 text-sm">Specialties</span><div className="flex flex-wrap gap-1 mt-1">{reviewingApplication.specialties.map((s) => (<span key={s} className="text-xs bg-wow-accent px-2 py-1 rounded capitalize">{s.replace('_', ' ')}</span>))}</div></div>
                {reviewingApplication.raiderio_url && (<div><span className="text-gray-400 text-sm">Raider.io</span><p><a href={reviewingApplication.raiderio_url} target="_blank" rel="noopener noreferrer" className="text-blue-400 hover:underline break-all">{reviewingApplication.raiderio_url}</a></p></div>)}
                {reviewingApplication.warcraftlogs_url && (<div><span className="text-gray-400 text-sm">Warcraftlogs</span><p><a href={reviewingApplication.warcraftlogs_url} target="_blank" rel="noopener noreferrer" className="text-blue-400 hover:underline break-all">{reviewingApplication.warcraftlogs_url}</a></p></div>)}
                <div><span className="text-gray-400 text-sm">Applied</span><p className="font-medium">{formatDate(reviewingApplication.created_at)}</p></div>
                <div><span className="text-gray-400 text-sm">Status</span><p className={`font-medium capitalize ${reviewingApplication.status === 'pending' ? 'text-yellow-400' : reviewingApplication.status === 'reviewing' ? 'text-blue-400' : reviewingApplication.status === 'approved' ? 'text-green-400' : 'text-red-400'}`}>{reviewingApplication.status}</p></div>
              </div>
            </div>
            <div className="mb-6"><span className="text-gray-400 text-sm">Experience</span><p className="mt-1 text-gray-300 bg-wow-dark p-3 rounded whitespace-pre-wrap">{reviewingApplication.experience_description}</p></div>
            <form onSubmit={(e) => { e.preventDefault(); const form = e.target as HTMLFormElement; const formData = new FormData(form); const action = (e.nativeEvent as SubmitEvent).submitter?.getAttribute('data-action'); reviewApplicationMutation.mutate({ id: reviewingApplication.id, data: { approved: action === 'approve', admin_notes: formData.get('admin_notes') as string || undefined } }) }} className="space-y-4">
              <div><label className="block text-sm mb-1">Admin Notes (optional)</label><textarea name="admin_notes" className="input w-full" rows={3} placeholder="Notes about this application..." defaultValue={reviewingApplication.admin_notes || ''} /></div>
              <div className="flex space-x-3">
                <button type="button" onClick={() => setReviewingApplication(null)} className="btn-secondary flex-1">Cancel</button>
                {reviewingApplication.status !== 'rejected' && (<button type="submit" data-action="reject" className="bg-red-600 hover:bg-red-700 text-white px-4 py-2 rounded flex-1" disabled={reviewApplicationMutation.isPending}>Reject</button>)}
                {reviewingApplication.status !== 'approved' && (<button type="submit" data-action="approve" className="bg-green-600 hover:bg-green-700 text-white px-4 py-2 rounded flex-1" disabled={reviewApplicationMutation.isPending}>Approve</button>)}
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Advertiser Application Review Modal */}
      {reviewingAdvertiserApplication && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
          <div className="bg-wow-card rounded-lg p-6 max-w-2xl w-full max-h-[90vh] overflow-y-auto">
            <h2 className="text-xl font-bold mb-4">Review Advertiser Application</h2>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mb-6">
              <div className="space-y-3">
                <div><span className="text-gray-400 text-sm">Discord</span><p className="font-medium">{reviewingAdvertiserApplication.discord_username}</p><p className="text-xs text-gray-500">{reviewingAdvertiserApplication.discord_id}</p></div>
                <div><span className="text-gray-400 text-sm">Character</span><p className="font-medium">{reviewingAdvertiserApplication.character_name}-{reviewingAdvertiserApplication.character_realm}</p><p className="text-xs text-gray-500">{reviewingAdvertiserApplication.region}</p></div>
                <div><span className="text-gray-400 text-sm">Experience Level</span><p className="font-medium capitalize">{reviewingAdvertiserApplication.experience_level.replace('_', ' ')}</p></div>
                <div><span className="text-gray-400 text-sm">Availability</span><p className="font-medium">{reviewingAdvertiserApplication.availability} hours/week</p></div>
              </div>
              <div className="space-y-3">
                <div><span className="text-gray-400 text-sm">Languages</span><div className="flex flex-wrap gap-1 mt-1">{reviewingAdvertiserApplication.languages.map((lang) => (<span key={lang} className="text-xs bg-blue-600/30 px-2 py-1 rounded">{lang}</span>))}</div></div>
                {reviewingAdvertiserApplication.previous_communities && (<div><span className="text-gray-400 text-sm">Previous Communities</span><p className="text-sm text-gray-300">{reviewingAdvertiserApplication.previous_communities}</p></div>)}
                <div><span className="text-gray-400 text-sm">Applied</span><p className="font-medium">{formatDate(reviewingAdvertiserApplication.created_at)}</p></div>
                <div><span className="text-gray-400 text-sm">Status</span><p className={`font-medium capitalize ${reviewingAdvertiserApplication.status === 'pending' ? 'text-yellow-400' : reviewingAdvertiserApplication.status === 'reviewing' ? 'text-blue-400' : reviewingAdvertiserApplication.status === 'approved' ? 'text-green-400' : 'text-red-400'}`}>{reviewingAdvertiserApplication.status}</p></div>
              </div>
            </div>
            <div className="mb-6"><span className="text-gray-400 text-sm">Why do they want to join?</span><p className="mt-1 text-gray-300 bg-wow-dark p-3 rounded whitespace-pre-wrap">{reviewingAdvertiserApplication.why_join}</p></div>
            <form onSubmit={(e) => { e.preventDefault(); const form = e.target as HTMLFormElement; const formData = new FormData(form); const action = (e.nativeEvent as SubmitEvent).submitter?.getAttribute('data-action'); reviewAdvertiserApplicationMutation.mutate({ id: reviewingAdvertiserApplication.id, data: { approved: action === 'approve', admin_notes: formData.get('admin_notes') as string || undefined } }) }} className="space-y-4">
              <div><label className="block text-sm mb-1">Admin Notes (optional)</label><textarea name="admin_notes" className="input w-full" rows={3} placeholder="Notes about this application..." defaultValue={reviewingAdvertiserApplication.admin_notes || ''} /></div>
              <div className="flex space-x-3">
                <button type="button" onClick={() => setReviewingAdvertiserApplication(null)} className="btn-secondary flex-1">Cancel</button>
                {reviewingAdvertiserApplication.status !== 'rejected' && (<button type="submit" data-action="reject" className="bg-red-600 hover:bg-red-700 text-white px-4 py-2 rounded flex-1" disabled={reviewAdvertiserApplicationMutation.isPending}>Reject</button>)}
                {reviewingAdvertiserApplication.status !== 'approved' && (<button type="submit" data-action="approve" className="bg-green-600 hover:bg-green-700 text-white px-4 py-2 rounded flex-1" disabled={reviewAdvertiserApplicationMutation.isPending}>Approve</button>)}
              </div>
            </form>
          </div>
        </div>
      )}
    </>
  )
}
