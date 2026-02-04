import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useAuth } from '../../../context/AuthContext'
import { adminApi, User } from '../../../services/api'

const formatDate = (dateString: string) =>
  new Date(dateString).toLocaleDateString('en-US', {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })

export default function UsersTab() {
  const { user, isAuthenticated } = useAuth()
  const queryClient = useQueryClient()
  const [userSearch, setUserSearch] = useState('')
  const [userRoleFilter, setUserRoleFilter] = useState<string>('')
  const [selectedUserForAction, setSelectedUserForAction] = useState<User | null>(null)
  const [showBanModal, setShowBanModal] = useState(false)
  const [banReason, setBanReason] = useState('')

  const { data: usersData } = useQuery({
    queryKey: ['admin-users'],
    queryFn: () => adminApi.listUsers(),
    enabled: isAuthenticated && user?.role === 'admin',
  })

  const banUserMutation = useMutation({
    mutationFn: ({ id, ban, reason }: { id: string; ban: boolean; reason?: string }) =>
      adminApi.banUser(id, ban, reason),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-users'] })
      setSelectedUserForAction(null)
      setShowBanModal(false)
      setBanReason('')
    },
  })

  const deleteUserMutation = useMutation({
    mutationFn: (id: string) => adminApi.deleteUser(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-users'] })
      setSelectedUserForAction(null)
    },
  })

  const updateUserRoleMutation = useMutation({
    mutationFn: ({ id, role }: { id: string; role: string }) =>
      adminApi.updateUser(id, { role }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-users'] })
      setSelectedUserForAction(null)
    },
  })

  const users: User[] = usersData?.data || []
  const filteredUsers = users.filter((u) => {
    const matchesSearch = !userSearch ||
      u.discord_username.toLowerCase().includes(userSearch.toLowerCase()) ||
      u.discord_id.includes(userSearch)
    const matchesRole = !userRoleFilter || u.role === userRoleFilter
    return matchesSearch && matchesRole
  })

  return (
    <>
      <div className="card p-4 sm:p-6">
        <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4 mb-6">
          <h2 className="text-lg sm:text-xl font-bold">Users ({filteredUsers.length})</h2>
          <div className="flex flex-wrap gap-2 w-full sm:w-auto">
            <input
              type="text"
              placeholder="Search by name or Discord ID..."
              value={userSearch}
              onChange={(e) => setUserSearch(e.target.value)}
              className="input text-sm flex-1 sm:flex-none sm:w-64"
            />
            <select
              value={userRoleFilter}
              onChange={(e) => setUserRoleFilter(e.target.value)}
              className="select text-sm"
            >
              <option value="">All Roles</option>
              <option value="admin">Admin</option>
              <option value="booster">Booster</option>
              <option value="advertiser">Advertiser</option>
              <option value="customer">Customer</option>
            </select>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full">
            <thead>
              <tr className="text-left text-gray-400 border-b border-gray-700">
                <th className="pb-3 pr-4">User</th>
                <th className="pb-3 pr-4">Discord ID</th>
                <th className="pb-3 pr-4">Role</th>
                <th className="pb-3 pr-4">Status</th>
                <th className="pb-3 pr-4">Joined</th>
                <th className="pb-3 pr-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody>
              {filteredUsers.map((u) => (
                <tr key={u.id} className={`border-b border-gray-800 ${u.is_banned ? 'opacity-50' : ''}`}>
                  <td className="py-4 pr-4">
                    <div className="flex items-center space-x-2">
                      {u.discord_avatar && (
                        <img src={u.discord_avatar} alt="" className="w-8 h-8 rounded-full" />
                      )}
                      <div>
                        <span className="block">{u.discord_username}</span>
                        {u.is_guild_member && (
                          <span className="text-xs text-green-400">Guild Member</span>
                        )}
                      </div>
                    </div>
                  </td>
                  <td className="py-4 pr-4 font-mono text-sm">{u.discord_id}</td>
                  <td className="py-4 pr-4">
                    <span className={`px-2 py-1 rounded text-sm ${
                      u.role === 'admin' ? 'bg-red-500/20 text-red-400' :
                      u.role === 'booster' ? 'bg-blue-500/20 text-blue-400' :
                      u.role === 'advertiser' ? 'bg-purple-500/20 text-purple-400' :
                      'bg-gray-500/20 text-gray-400'
                    }`}>
                      {u.role}
                    </span>
                  </td>
                  <td className="py-4 pr-4">
                    {u.is_banned ? (
                      <span className="px-2 py-1 rounded text-sm bg-red-500/20 text-red-400">
                        Banned
                      </span>
                    ) : (
                      <span className="px-2 py-1 rounded text-sm bg-green-500/20 text-green-400">
                        Active
                      </span>
                    )}
                  </td>
                  <td className="py-4 pr-4 text-gray-400">{formatDate(u.created_at)}</td>
                  <td className="py-4 pr-4 text-right">
                    <div className="relative inline-block">
                      <button
                        onClick={() => setSelectedUserForAction(selectedUserForAction?.id === u.id ? null : u)}
                        className="p-2 hover:bg-gray-700 rounded transition-colors"
                        disabled={u.role === 'admin'}
                      >
                        <svg className="w-5 h-5" fill="currentColor" viewBox="0 0 20 20">
                          <path d="M10 6a2 2 0 110-4 2 2 0 010 4zM10 12a2 2 0 110-4 2 2 0 010 4zM10 18a2 2 0 110-4 2 2 0 010 4z" />
                        </svg>
                      </button>
                      {selectedUserForAction?.id === u.id && u.role !== 'admin' && (
                        <div className="absolute right-0 mt-2 w-48 bg-midnight-elevated rounded-lg shadow-xl border border-gray-700 z-50">
                          <div className="py-1">
                            <button
                              onClick={() => updateUserRoleMutation.mutate({ id: u.id, role: u.role === 'booster' ? 'customer' : 'booster' })}
                              className="w-full px-4 py-2 text-left text-sm hover:bg-gray-700 flex items-center gap-2"
                            >
                              <span className="text-blue-400">&#8596;</span>
                              {u.role === 'booster' ? 'Demote to Customer' : 'Promote to Booster'}
                            </button>
                            <button
                              onClick={() => {
                                if (u.is_banned) {
                                  banUserMutation.mutate({ id: u.id, ban: false })
                                } else {
                                  setShowBanModal(true)
                                }
                              }}
                              className="w-full px-4 py-2 text-left text-sm hover:bg-gray-700 flex items-center gap-2"
                            >
                              <span className={u.is_banned ? 'text-green-400' : 'text-yellow-400'}>
                                {u.is_banned ? '\u2713' : '\u26D4'}
                              </span>
                              {u.is_banned ? 'Unban User' : 'Ban User'}
                            </button>
                            <button
                              onClick={() => {
                                if (confirm(`Are you sure you want to delete ${u.discord_username}? This cannot be undone.`)) {
                                  deleteUserMutation.mutate(u.id)
                                }
                              }}
                              className="w-full px-4 py-2 text-left text-sm hover:bg-gray-700 text-red-400 flex items-center gap-2"
                            >
                              <span>&#128465;</span>
                              Delete User
                            </button>
                          </div>
                        </div>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
              {filteredUsers.length === 0 && (
                <tr>
                  <td colSpan={6} className="py-8 text-center text-gray-400">
                    {userSearch || userRoleFilter ? 'No users match your search' : 'No users found'}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Ban User Modal */}
      {showBanModal && selectedUserForAction && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
          <div className="bg-midnight-elevated rounded-lg p-6 max-w-md w-full">
            <h3 className="text-xl font-bold mb-4">Ban User</h3>
            <p className="text-gray-400 mb-4">
              Are you sure you want to ban <span className="text-white font-semibold">{selectedUserForAction.discord_username}</span>?
            </p>
            <div className="mb-4">
              <label className="block text-sm text-gray-400 mb-2">Ban Reason (optional)</label>
              <textarea
                value={banReason}
                onChange={(e) => setBanReason(e.target.value)}
                className="input w-full h-24 resize-none"
                placeholder="Enter reason for ban..."
              />
            </div>
            <div className="flex gap-3 justify-end">
              <button
                onClick={() => {
                  setShowBanModal(false)
                  setBanReason('')
                  setSelectedUserForAction(null)
                }}
                className="btn-secondary"
              >
                Cancel
              </button>
              <button
                onClick={() => banUserMutation.mutate({
                  id: selectedUserForAction.id,
                  ban: true,
                  reason: banReason || undefined
                })}
                className="btn-primary bg-red-600 hover:bg-red-700"
                disabled={banUserMutation.isPending}
              >
                {banUserMutation.isPending ? 'Banning...' : 'Ban User'}
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  )
}
