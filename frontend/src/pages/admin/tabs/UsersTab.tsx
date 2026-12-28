import { formatDateTime, formatGold } from '../../../utils/format'
import { useState, useMemo } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useAuth } from '../../../context/AuthContext'
import { adminApi, User } from '../../../services/api'
import { hasPermission, hasRole } from '../../../services/api/auth'

const ALL_PERMISSIONS = [
  { key: 'MANAGE_ORDERS', label: 'Manage Orders' },
  { key: 'MANAGE_PAYMENTS', label: 'Manage Payments' },
  { key: 'MANAGE_USERS', label: 'Manage Users' },
  { key: 'MANAGE_RECRUITMENT', label: 'Manage Recruitment' },
  { key: 'MANAGE_TIERS', label: 'Manage Tiers' },
  { key: 'VIEW_AUDIT_LOGS', label: 'View Audit Logs' },
  { key: 'MANAGE_SYSTEM', label: 'Manage System' },
  { key: 'MANAGE_CATALOG', label: 'Manage Catalog' },
]
import { DataTable, type Column, SlidePanel, ConfirmAction, useToast } from '../../../components/admin/shared'
import { apiReason } from '../../../utils/apiError'
const ROLE_BADGE: Record<string, string> = {
  admin: 'bg-red-500/20 text-red-400',
  booster: 'bg-blue-500/20 text-blue-400',
  advertiser: 'bg-purple-500/20 text-purple-400',
  customer: 'bg-gray-500/20 text-gray-400',
}

const ROLE_OPTIONS = ['admin', 'booster', 'advertiser', 'customer'] as const

const TIER_OPTIONS = ['bronze', 'silver', 'gold', 'platinum', 'diamond'] as const
const TIER_BADGE: Record<string, string> = {
  bronze: 'bg-amber-600/20 text-amber-500',
  silver: 'bg-gray-400/20 text-gray-300',
  gold: 'bg-yellow-500/20 text-wow-gold',
  platinum: 'bg-blue-300/20 text-blue-200',
  diamond: 'bg-cyan-300/20 text-cyan-300',
}

export default function UsersTab() {
  const { user, isAuthenticated } = useAuth()
  const queryClient = useQueryClient()
  const { addToast } = useToast()

  const [roleFilter, setRoleFilter] = useState<string>('')
  const [selectedUser, setSelectedUser] = useState<User | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<User | null>(null)
  const [banTarget, setBanTarget] = useState<User | null>(null)
  const [banReason, setBanReason] = useState('')

  const usersQuery = useQuery({
    queryKey: ['admin-users'],
    queryFn: () => adminApi.listUsers(),
    enabled: isAuthenticated && hasRole(user, 'admin'),
  })
  const { data: usersData, isLoading } = usersQuery

  const banUserMutation = useMutation({
    mutationFn: ({ id, ban, reason }: { id: string; ban: boolean; reason?: string }) =>
      adminApi.banUser(id, ban, reason),
    onSuccess: ({ data }, variables) => {
      queryClient.invalidateQueries({ queryKey: ['admin-users'] })
      setBanTarget(null)
      setBanReason('')
      addToast({
        type: data.discord ? 'success' : 'warning',
        title: variables.ban ? 'User banned' : 'User unbanned',
        message: data.discord ? data.message : `${data.message}: do it in the server.`,
      })
      // Refresh panel data if still open
      if (selectedUser && selectedUser.id === variables.id) {
        setSelectedUser((prev) =>
          prev ? { ...prev, is_banned: variables.ban, ban_reason: variables.reason ?? null } : null,
        )
      }
    },
    onError: (error: unknown) => {
      addToast({ type: 'error', title: 'Action failed', message: apiReason(error, 'Could not update ban status. Try again.') })
    },
  })

  const deleteUserMutation = useMutation({
    mutationFn: (id: string) => adminApi.deleteUser(id),
    onSuccess: ({ data }) => {
      queryClient.invalidateQueries({ queryKey: ['admin-users'] })
      setDeleteTarget(null)
      setSelectedUser(null)
      addToast({
        type: data.discord ? 'success' : 'warning',
        title: 'User deleted',
        message: data.discord ? data.message : `${data.message}: do it in the server.`,
      })
    },
    onError: (error: unknown) => {
      addToast({ type: 'error', title: 'Delete failed', message: apiReason(error, 'Could not delete user. Try again.') })
    },
  })

  const updateUserRolesMutation = useMutation({
    mutationFn: ({ id, roles }: { id: string; roles: string[] }) =>
      adminApi.updateUser(id, { roles }),
    onSuccess: ({ data }, variables) => {
      queryClient.invalidateQueries({ queryKey: ['admin-users'] })
      addToast(data.roles_in_discord === false
        ? {
            type: 'warning', title: 'Roles updated here',
            message: 'Discord did not change it, and the website follows the server: change it there, or it goes back in some minutes.',
          }
        : { type: 'success', title: 'Roles updated', message: `User roles updated.` })
      if (selectedUser && selectedUser.id === variables.id) {
        setSelectedUser((prev) =>
          prev ? { ...prev, roles: variables.roles } : null,
        )
      }
    },
    onError: (err: unknown) => {
      addToast({ type: 'error', title: 'Update failed', message: apiReason(err, 'Could not update user roles. Try again.') })
    },
  })

  const updateTierMutation = useMutation({
    mutationFn: ({ id, advertiser_tier }: { id: string; advertiser_tier: string }) =>
      adminApi.overrideTier(id, advertiser_tier, 'Admin override from user management'),
    onSuccess: (_data, variables) => {
      queryClient.invalidateQueries({ queryKey: ['admin-users'] })
      addToast({ type: 'success', title: 'Tier updated', message: `Advertiser tier set to ${variables.advertiser_tier}.` })
      if (selectedUser && selectedUser.id === variables.id) {
        setSelectedUser((prev) =>
          prev ? { ...prev, advertiser_tier: variables.advertiser_tier as User['advertiser_tier'] } : null,
        )
      }
    },
    onError: (err: any) => {
      addToast({ type: 'error', title: 'Update failed', message: apiReason(err, 'Could not update advertiser tier.') })
    },
  })

  const updatePermissionsMutation = useMutation({
    mutationFn: ({ id, permissions }: { id: string; permissions: string[] }) =>
      adminApi.updatePermissions(id, permissions),
    onSuccess: (_data, variables) => {
      queryClient.invalidateQueries({ queryKey: ['admin-users'] })
      addToast({ type: 'success', title: 'Permissions updated' })
      if (selectedUser && selectedUser.id === variables.id) {
        setSelectedUser((prev) =>
          prev ? { ...prev, admin_permissions: variables.permissions } : null,
        )
      }
    },
    onError: (err: any) => {
      addToast({ type: 'error', title: 'Update failed', message: apiReason(err, 'Could not update permissions.') })
    },
  })

  const allUsers: User[] = usersData?.data || []
  const filteredUsers = useMemo(
    () => (roleFilter ? allUsers.filter((u) => (u.roles || [u.role]).includes(roleFilter)) : allUsers),
    [allUsers, roleFilter],
  )

  const columns: Column<User>[] = useMemo(
    () => [
      {
        key: 'discord_username',
        header: 'User',
        sortable: true,
        render: (u) => (
          <div className="flex items-center gap-2">
            {u.discord_avatar ? (
              <img src={u.discord_avatar} alt="" className="w-8 h-8 rounded-full shrink-0" />
            ) : (
              <div className="w-8 h-8 rounded-full bg-wow-accent/50 shrink-0" />
            )}
            <div className="min-w-0">
              <span className="block text-white truncate">{u.discord_username}</span>
              {u.is_guild_member && (
                <span className="text-xs text-green-400">Guild Member</span>
              )}
            </div>
          </div>
        ),
        csvValue: (u) => u.discord_username,
      },
      {
        key: 'discord_id',
        header: 'Discord ID',
        sortable: true,
        render: (u) => <span className="font-mono text-xs">{u.discord_id}</span>,
      },
      {
        key: 'role',
        header: 'Roles',
        sortable: true,
        render: (u) => (
          <div className="flex flex-wrap gap-1">
            {(u.roles || [u.role]).filter(r => r !== 'customer').map(r => (
              <span key={r} className={`px-2 py-0.5 rounded text-xs capitalize ${ROLE_BADGE[r] || ROLE_BADGE.customer}`}>
                {r}
              </span>
            ))}
            {(u.roles || [u.role]).every(r => r === 'customer') && (
              <span className={`px-2 py-0.5 rounded text-xs capitalize ${ROLE_BADGE.customer}`}>customer</span>
            )}
          </div>
        ),
      },
      {
        key: 'is_banned',
        header: 'Status',
        render: (u) =>
          u.is_banned ? (
            <span className="px-2 py-1 rounded text-xs bg-red-500/20 text-red-400">Banned</span>
          ) : (
            <span className="px-2 py-1 rounded text-xs bg-green-500/20 text-green-400">Active</span>
          ),
        csvValue: (u) => (u.is_banned ? 'Banned' : 'Active'),
      },
      {
        key: 'created_at',
        header: 'Joined',
        sortable: true,
        render: (u) => <span className="text-gray-400 text-xs">{formatDateTime(u.created_at)}</span>,
      },
    ],
    [],
  )

  // -- Panel footer actions --
  const isSuperadmin = hasPermission(user, '*')
  const selectedUserRoles = selectedUser?.roles || [selectedUser?.role || 'customer']

  const toggleRole = (role: string) => {
    if (!selectedUser || role === 'customer') return
    const current = new Set(selectedUserRoles)
    if (current.has(role)) {
      current.delete(role)
    } else {
      current.add(role)
    }
    if (!current.has('customer')) current.add('customer')
    const newRoles = Array.from(current)
    updateUserRolesMutation.mutate({ id: selectedUser.id, roles: newRoles })
  }

  const panelFooter = selectedUser && (isSuperadmin || !selectedUserRoles.includes('admin')) && (
    <div className="flex flex-wrap gap-2 items-center">
      <div className="flex gap-3 items-center">
        <label className="flex items-center gap-1.5 text-sm text-gray-500 cursor-not-allowed">
          <input type="checkbox" checked disabled className="accent-wow-gold" />
          Customer
        </label>
        {['booster', 'advertiser'].map(role => (
          <label key={role} className="flex items-center gap-1.5 text-sm text-gray-300 cursor-pointer">
            <input
              type="checkbox"
              checked={selectedUserRoles.includes(role)}
              onChange={() => toggleRole(role)}
              disabled={updateUserRolesMutation.isPending}
              className="accent-wow-gold"
            />
            {role.charAt(0).toUpperCase() + role.slice(1)}
          </label>
        ))}
        <label className="flex items-center gap-1.5 text-sm text-gray-500 cursor-not-allowed">
          <input
            type="checkbox"
            checked={selectedUserRoles.includes('admin')}
            disabled
            aria-describedby="admin-role-hint"
            className="accent-wow-gold"
          />
          Admin
        </label>
      </div>
      <p id="admin-role-hint" className="w-full text-xs text-gray-500">
        The Admin role is given and taken away in the Discord server. The website follows it.
      </p>

      <button
        type="button"
        onClick={() => {
          if (selectedUser.is_banned) {
            banUserMutation.mutate({ id: selectedUser.id, ban: false })
          } else {
            setBanTarget(selectedUser)
          }
        }}
        disabled={banUserMutation.isPending}
        className={`text-sm px-3 py-1.5 rounded transition-colors disabled:opacity-50 ${
          selectedUser.is_banned
            ? 'bg-green-600 hover:bg-green-700 text-white'
            : 'bg-yellow-600 hover:bg-yellow-700 text-white'
        }`}
      >
        {selectedUser.is_banned ? 'Unban User' : 'Ban User'}
      </button>

      <button
        type="button"
        onClick={() => setDeleteTarget(selectedUser)}
        className="text-sm px-3 py-1.5 rounded border-2 border-red-500 text-red-400 hover:bg-red-500/20 transition-colors ml-auto"
      >
        Delete User
      </button>
    </div>
  )

  return (
    <>
      <div className="card p-4 sm:p-6">
        <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4 mb-4">
          <h2 className="text-lg sm:text-xl font-bold">
            Users{usersData && ` (${filteredUsers.length})`}
          </h2>
          <select
            value={roleFilter}
            onChange={(e) => setRoleFilter(e.target.value)}
            className="select text-sm w-full sm:w-40"
          >
            <option value="">All Roles</option>
            {ROLE_OPTIONS.map((r) => (
              <option key={r} value={r}>
                {r.charAt(0).toUpperCase() + r.slice(1)}
              </option>
            ))}
          </select>
        </div>

        <DataTable<User>
          columns={columns}
          data={filteredUsers}
          isLoading={isLoading}
          from={{ query: usersQuery, what: 'the users' }}
          searchPlaceholder="Search by name or Discord ID..."
          searchKeys={['discord_username', 'discord_id']}
          onRowClick={setSelectedUser}
          emptyMessage="No users found"
          emptyDescription={roleFilter ? 'No users match the selected role' : 'No users registered yet'}
          exportFilename="users-export"
        />
      </div>

      {/* User Detail Panel */}
      <SlidePanel
        isOpen={selectedUser !== null}
        onClose={() => setSelectedUser(null)}
        title={selectedUser?.discord_username ?? 'User Detail'}
        footer={panelFooter}
        width="lg"
      >
        {selectedUser && (
          <div className="space-y-6">
            {/* Avatar + Name */}
            <div className="flex items-center gap-4">
              {selectedUser.discord_avatar ? (
                <img src={selectedUser.discord_avatar} alt="" className="w-16 h-16 rounded-full" />
              ) : (
                <div className="w-16 h-16 rounded-full bg-wow-accent/50" />
              )}
              <div>
                <h3 className="text-lg font-semibold text-white">{selectedUser.discord_username}</h3>
                <p className="text-sm text-gray-400 font-mono">{selectedUser.discord_id}</p>
              </div>
            </div>

            {/* Info grid */}
            <div className="grid grid-cols-2 gap-4">
              <DetailField label="Role">
                <span className={`px-2 py-1 rounded text-xs capitalize ${ROLE_BADGE[selectedUser.role] || ROLE_BADGE.customer}`}>
                  {selectedUser.role}
                </span>
              </DetailField>

              <DetailField label="Status">
                {selectedUser.is_banned ? (
                  <span className="px-2 py-1 rounded text-xs bg-red-500/20 text-red-400">Banned</span>
                ) : (
                  <span className="px-2 py-1 rounded text-xs bg-green-500/20 text-green-400">Active</span>
                )}
              </DetailField>

              <DetailField label="Guild Member">
                <span className={selectedUser.is_guild_member ? 'text-green-400' : 'text-gray-500'}>
                  {selectedUser.is_guild_member ? 'Yes' : 'No'}
                </span>
              </DetailField>

              <DetailField label="Available">
                <span className={selectedUser.is_available ? 'text-green-400' : 'text-gray-500'}>
                  {selectedUser.is_available ? 'Yes' : 'No'}
                </span>
              </DetailField>

              <DetailField label="Completed Orders">
                <span className="text-white">{selectedUser.total_completed}</span>
              </DetailField>

              <DetailField label="Avg Rating">
                <span className="text-wow-gold">
                  {selectedUser.average_rating !== null
                    ? selectedUser.average_rating.toFixed(1)
                    : 'N/A'}
                </span>
              </DetailField>

              {selectedUser.battle_tag && (
                <DetailField label="Battle Tag">
                  <span className="text-white">{selectedUser.battle_tag}</span>
                </DetailField>
              )}

              {selectedUser.email && (
                <DetailField label="Email">
                  <span className="text-white text-xs break-all">{selectedUser.email}</span>
                </DetailField>
              )}

              <DetailField label="Joined">
                <span className="text-gray-300 text-xs">{formatDateTime(selectedUser.created_at)}</span>
              </DetailField>

              {selectedUser.referral_code && (
                <DetailField label="Referral Code">
                  <span className="text-white font-mono text-xs">{selectedUser.referral_code}</span>
                </DetailField>
              )}
            </div>

            {/* Advertiser Tier Override */}
            {hasRole(selectedUser, 'advertiser') && (
              <div className="border border-midnight-purple/20 rounded-lg p-4 space-y-3">
                <div className="flex items-center justify-between">
                  <span className="text-sm font-semibold text-gray-300">Advertiser Tier</span>
                  <span className={`px-2 py-1 rounded text-xs capitalize ${TIER_BADGE[selectedUser.advertiser_tier] || TIER_BADGE.bronze}`}>
                    {selectedUser.advertiser_tier}
                  </span>
                </div>
                <div className="text-xs text-gray-400">
                  Gold sold: {formatGold((selectedUser.total_advertised_gold ?? 0))}. The tier depends on their orders of the last 30 days, not on it.
                </div>
                {hasPermission(user, 'MANAGE_TIERS') && <div className="flex items-center gap-2">
                  <select
                    value={selectedUser.advertiser_tier}
                    onChange={(e) =>
                      updateTierMutation.mutate({
                        id: selectedUser.id,
                        advertiser_tier: e.target.value,
                      })
                    }
                    disabled={updateTierMutation.isPending}
                    className="select text-sm flex-1"
                  >
                    {TIER_OPTIONS.map((t) => (
                      <option key={t} value={t}>
                        {t.charAt(0).toUpperCase() + t.slice(1)}
                      </option>
                    ))}
                  </select>
                  <span className="text-xs text-gray-500">Override</span>
                </div>}
              </div>
            )}

            {/* Admin Permissions */}
            {hasRole(selectedUser, 'admin') && hasPermission(user, '*') && selectedUser.id !== user?.id && (
              <div className="border border-midnight-purple/20 rounded-lg p-4 space-y-3">
                <div className="text-sm font-semibold text-gray-300">Admin Permissions</div>
                {selectedUser.admin_permissions?.includes('*') ? (
                  <div className="text-xs text-green-400 bg-green-500/10 rounded p-2">
                    Superadmin — full access to everything
                  </div>
                ) : (
                  <div className="space-y-2">
                    {ALL_PERMISSIONS.map((perm) => {
                      const currentPerms = selectedUser.admin_permissions || []
                      const isChecked = currentPerms.includes(perm.key)
                      return (
                        <label key={perm.key} className="flex items-center gap-2 cursor-pointer text-sm">
                          <input
                            type="checkbox"
                            checked={isChecked}
                            onChange={() => {
                              const newPerms = isChecked
                                ? currentPerms.filter((p: string) => p !== perm.key)
                                : [...currentPerms, perm.key]
                              if (newPerms.length === 0) {
                                addToast({ type: 'error', title: 'Cannot remove all permissions' })
                                return
                              }
                              updatePermissionsMutation.mutate({
                                id: selectedUser.id,
                                permissions: newPerms,
                              })
                            }}
                            disabled={updatePermissionsMutation.isPending}
                            className="form-checkbox rounded"
                          />
                          <span className={isChecked ? 'text-white' : 'text-gray-500'}>{perm.label}</span>
                        </label>
                      )
                    })}
                    <button
                      onClick={() => updatePermissionsMutation.mutate({
                        id: selectedUser.id,
                        permissions: ['*'],
                      })}
                      disabled={updatePermissionsMutation.isPending}
                      className="text-xs text-purple-400 hover:text-purple-300 mt-1"
                    >
                      Grant Superadmin
                    </button>
                  </div>
                )}
                {selectedUser.admin_permissions?.includes('*') && (
                  <button
                    onClick={() => updatePermissionsMutation.mutate({
                      id: selectedUser.id,
                      permissions: ALL_PERMISSIONS.map(p => p.key),
                    })}
                    disabled={updatePermissionsMutation.isPending}
                    className="text-xs text-orange-400 hover:text-orange-300"
                  >
                    Revoke Superadmin (keep all permissions)
                  </button>
                )}
              </div>
            )}
            {hasRole(selectedUser, 'admin') && selectedUser.id === user?.id && (
              <div className="border border-green-500/20 rounded-lg p-4">
                <div className="text-sm text-green-400">Your Account — Superadmin</div>
                <div className="text-xs text-gray-500 mt-1">You cannot modify your own permissions</div>
              </div>
            )}

            {/* Ban reason if banned */}
            {selectedUser.is_banned && selectedUser.ban_reason && (
              <div>
                <span className="text-xs text-gray-400 uppercase tracking-wider">Ban Reason</span>
                <p className="mt-1 text-sm text-red-300 bg-red-500/10 rounded p-3">
                  {selectedUser.ban_reason}
                </p>
              </div>
            )}
          </div>
        )}
      </SlidePanel>

      {/* Ban Confirmation / Reason Dialog */}
      {banTarget && (
        <div className="fixed inset-0 z-[90] flex items-center justify-center p-4">
          <div
            className="absolute inset-0 bg-black/60 animate-fade-in"
            onClick={() => {
              setBanTarget(null)
              setBanReason('')
            }}
            aria-hidden="true"
          />
          <div className="relative bg-wow-card rounded-lg shadow-xl border border-gray-700 max-w-md w-full p-6 animate-fade-in">
            <h3 className="text-lg font-semibold text-white mb-2">Ban User</h3>
            <p className="text-sm text-gray-400 mb-4">
              Are you sure you want to ban <span className="text-white font-semibold">{banTarget.discord_username}</span>?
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
                type="button"
                onClick={() => {
                  setBanTarget(null)
                  setBanReason('')
                }}
                className="px-4 py-2 rounded text-sm text-gray-400 hover:text-white hover:bg-gray-700 transition-colors"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={() =>
                  banUserMutation.mutate({
                    id: banTarget.id,
                    ban: true,
                    reason: banReason || undefined,
                  })
                }
                className="px-4 py-2 rounded text-sm border-2 border-red-500 text-red-400 hover:bg-red-500/20 transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
                disabled={banUserMutation.isPending}
              >
                {banUserMutation.isPending ? 'Banning...' : 'Ban User'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Delete Confirmation */}
      <ConfirmAction
        isOpen={deleteTarget !== null}
        onConfirm={() => {
          if (deleteTarget) deleteUserMutation.mutate(deleteTarget.id)
        }}
        onCancel={() => setDeleteTarget(null)}
        title="Delete User"
        message={`This will permanently delete ${deleteTarget?.discord_username ?? 'this user'}. This action cannot be undone.`}
        confirmLabel="Delete"
        variant="danger"
        requireConfirmText="DELETE"
        isPending={deleteUserMutation.isPending}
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
