import PageTitle from '../../../components/PageTitle'
import Avatar from '../../../components/Avatar'
import { LinkedNumbers } from '../../../components/admin/OrderLink'
import { formatDateTime, formatGold } from '../../../utils/format'
import { useState, useMemo, useEffect } from 'react'
import { useSearchParams } from 'react-router'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useAuth } from '../../../context/AuthContext'
import { adminApi, SPECIALTIES, User } from '../../../services/api'
import { hasPermission, hasRole } from '../../../services/api/auth'
import { DataTable, type Column, SlidePanel, ConfirmAction, useToast } from '../../../components/admin/shared'
import { apiReason } from '../../../utils/apiError'
import { PERMISSIONS } from '../../../utils/permissions'
import { TIER_COLORS } from '../../../utils/status'
const ROLE_BADGE: Record<string, string> = {
  admin: 'bg-red-500/20 text-red-400',
  booster: 'bg-blue-500/20 text-blue-400',
  advertiser: 'bg-purple-500/20 text-purple-400',
  customer: 'bg-gray-500/20 text-gray-400',
}

const ROLE_OPTIONS = ['admin', 'booster', 'advertiser', 'customer'] as const

const TIER_OPTIONS = ['bronze', 'silver', 'gold', 'platinum', 'diamond'] as const

export default function UsersTab() {
  const { user, isAuthenticated } = useAuth()
  const queryClient = useQueryClient()
  const { addToast } = useToast()

  const [roleFilter, setRoleFilter] = useState<string>('')
  const [selectedUser, setSelectedUser] = useState<User | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<User | null>(null)
  const [banTarget, setBanTarget] = useState<User | null>(null)
  const [banReason, setBanReason] = useState('')
  const [signOutTarget, setSignOutTarget] = useState<User | null>(null)

  const usersQuery = useQuery({
    queryKey: ['admin-users'],
    queryFn: () => adminApi.listUsers(),
    enabled: isAuthenticated && hasRole(user, 'admin'),
  })
  const { data: usersData, isLoading } = usersQuery

  // The notice of a warning opens the one that it is about
  const [searchParams, setSearchParams] = useSearchParams()
  const asked = searchParams.get('user')
  useEffect(() => {
    if (!asked || !usersData) return
    setSelectedUser(usersData.find(({ id }: User) => id === asked) ?? null)
    setSearchParams({}, { replace: true })
  }, [asked, usersData, setSearchParams])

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
        message: [data.discord ? data.message : `${data.message}: do it in the server.`, data.has_gold].filter(Boolean).join(' '),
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

  const signOutMutation = useMutation({
    mutationFn: (id: string) => adminApi.signOut(id),
    onSuccess: ({ data }) => addToast({ type: 'success', title: 'Signed out', message: data.message }),
    onError: (error: unknown) => addToast({ type: 'error', title: 'Action failed', message: apiReason(error, 'Could not sign them out. Try again.') }),
    onSettled: () => setSignOutTarget(null),
  })

  // Read again each time: something can have been closed since
  const deletionQuery = useQuery({
    queryKey: ['admin-user-deletion', deleteTarget?.id],
    queryFn: () => adminApi.beforeDeleting(deleteTarget!.id).then((answer) => answer.data),
    enabled: deleteTarget !== null,
    staleTime: 0,
    gcTime: 0,
    retry: false,
  })
  const deletion = deletionQuery.data
  const canDelete = !!deletion && !deletion.open.length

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
      if (data.has_gold) addToast({ type: 'warning', title: 'They still have gold', message: data.has_gold })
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

  const updateSpecialtiesMutation = useMutation({
    // The API takes the whole list, and they can have said something else in Discord since this page read it: only `word` changes
    mutationFn: async ({ id, word, isSaid }: { id: string; word: string; isSaid: boolean }) => {
      const users: User[] = await adminApi.listUsers(hasRole(selectedUser, 'booster') ? 'booster' : 'admin')  // and not every customer
      const others = ((users.find((one) => one.id === id) ?? selectedUser)?.said_specialties ?? []).filter((one) => one !== word)
      return adminApi.updateUser(id, { specialties: isSaid ? [...others, word] : others })
    },
    onSuccess: ({ data }, { id }) => {
      queryClient.invalidateQueries({ queryKey: ['admin-users'] })
      addToast({ type: 'success', title: 'What they boost is updated' })
      setSelectedUser((prev) =>
        prev?.id === id ? { ...prev, said_specialties: data.said_specialties } : prev,
      )
    },
    onError: (err: unknown) => {
      addToast({ type: 'error', title: 'Update failed', message: apiReason(err, 'Could not update what they boost. Try again.') })
    },
  })

  const allUsers: User[] = usersData || []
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
            <Avatar src={u.discord_avatar} name={u.discord_username} />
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
            {u.is_owner && <span className="px-2 py-0.5 rounded text-xs bg-wow-gold/20 text-wow-gold">Owner</span>}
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
  const isOwner = user?.is_owner === true
  const selectedUserRoles = selectedUser?.roles || [selectedUser?.role || 'customer']
  const canChange = isOwner || !selectedUserRoles.includes('admin')
  const said = selectedUser?.said_specialties ?? []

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

  const panelFooter = selectedUser && canChange && (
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
        {selectedUser.is_owner
          ? 'The owner is always an admin, whatever roles they have in the Discord server.'
          : 'The Admin role is given and taken away in the Discord server. The website follows it.'}
      </p>

      {!selectedUser.is_owner && <button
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
      </button>}

      {/* The owner does it from Settings for themselves */}
      {isOwner && !selectedUser.is_owner && <button
        type="button"
        onClick={() => setSignOutTarget(selectedUser)}
        className="text-sm px-3 py-1.5 rounded border border-gray-500 text-gray-300 hover:bg-gray-700 transition-colors"
      >
        Sign out everywhere
      </button>}

      {!selectedUser.is_owner && <button
        type="button"
        onClick={() => setDeleteTarget(selectedUser)}
        className="text-sm px-3 py-1.5 rounded border-2 border-red-500 text-red-400 hover:bg-red-500/20 transition-colors ml-auto"
      >
        Delete User
      </button>}
    </div>
  )

  return (
    <>
      <div className="card p-4 sm:p-6">
        <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4 mb-4">
          <PageTitle />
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
          emptyDescription="No users registered yet"
          isFiltered={!!roleFilter}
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
              <Avatar src={selectedUser.discord_avatar} name={selectedUser.discord_username} className="w-16 h-16 text-2xl" />
              <div className="min-w-0 break-words">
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

              {selectedUser.affiliate && (
                <div className={selectedUser.affiliate.owes > 0 ? 'col-span-2' : undefined}>
                  <DetailField label="Affiliate Balance">
                    <span className="text-wow-gold">{formatGold(selectedUser.affiliate.balance)}</span>
                    {selectedUser.affiliate.owes > 0 && (
                      <span className="block text-sm text-orange-400">
                        Owes {formatGold(selectedUser.affiliate.owes)}, of commissions that were taken back after they had used them. It comes off their next ones.
                      </span>
                    )}
                  </DetailField>
                </div>
              )}
            </div>

            {/* Advertiser Tier Override */}
            {hasRole(selectedUser, 'advertiser') && (
              <div className="border border-midnight-purple/20 rounded-lg p-4 space-y-3">
                <div className="flex items-center justify-between">
                  <span className="text-sm font-semibold text-gray-300">Advertiser Tier</span>
                  <span className={`px-2 py-1 rounded text-xs capitalize ${TIER_COLORS[selectedUser.advertiser_tier] || TIER_COLORS.bronze}`}>
                    {selectedUser.advertiser_tier}
                  </span>
                </div>
                <div className="text-xs text-gray-400">
                  Gold sold: {formatGold((selectedUser.total_advertised_gold ?? 0))}. The tier depends on their orders of the last 30 days, not on it.
                </div>
                {hasPermission(user, 'MANAGE_TIERS') && !isOwner && selectedUser.id === user?.id && (
                  <p className="text-sm text-gray-400">Nobody changes their own tier: another admin, or the owner, does it.</p>
                )}
                {hasPermission(user, 'MANAGE_TIERS') && (isOwner || !(selectedUser.is_owner || selectedUser.id === user?.id)) && <div className="flex items-center gap-2">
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

            {/* What they said that they boost */}
            {(hasRole(selectedUser, 'booster') || hasRole(selectedUser, 'admin')) && (
              <section aria-label="What They Boost" className="border border-midnight-purple/20 rounded-lg p-4 space-y-3">
                <div className="text-sm font-semibold text-gray-300">What They Boost</div>
                {!said.length ? (
                  <div className="text-xs text-gray-400">{selectedUser.said_specialties ? 'They do not say it.' : 'They have not said it yet.'}</div>
                ) : !canChange && (
                  <div className="text-sm text-white">{SPECIALTIES.filter(({ value }) => said.includes(value)).map(({ label }) => label).join(', ')}</div>
                )}
                {canChange && <div className="flex flex-wrap gap-x-4 gap-y-2">
                  {SPECIALTIES.map(({ value, label }) => {
                    const isSaid = said.includes(value)
                    return (
                      <label key={value} className="flex items-center gap-2 cursor-pointer text-sm">
                        <input
                          type="checkbox"
                          checked={isSaid}
                          onChange={() => updateSpecialtiesMutation.mutate({ id: selectedUser.id, word: value, isSaid: !isSaid })}
                          disabled={updateSpecialtiesMutation.isPending}
                          className="accent-wow-gold"
                        />
                        <span className={isSaid ? 'text-white' : 'text-gray-500'}>{label}</span>
                      </label>
                    )
                  })}
                </div>}
              </section>
            )}

            {/* Admin Permissions */}
            {selectedUser.is_owner ? (
              <div className="border border-wow-gold/30 rounded-lg p-4">
                <div className="text-sm text-wow-gold">The owner of the website</div>
                <div className="text-xs text-gray-400 mt-1">
                  They have every permission, and give them to the other admins. Nobody else can change their roles, their tier or their character, ban them or delete their account.
                </div>
              </div>
            ) : hasRole(selectedUser, 'admin') && (isOwner ? (
              <div className="border border-midnight-purple/20 rounded-lg p-4 space-y-2">
                <div className="text-sm font-semibold text-gray-300 mb-3">Admin Permissions</div>
                {Object.entries(PERMISSIONS).map(([permission, name]) => {
                  const currentPerms = selectedUser.admin_permissions || []
                  const isChecked = currentPerms.includes(permission)
                  return (
                    <label key={permission} className="flex items-center gap-2 cursor-pointer text-sm">
                      <input
                        type="checkbox"
                        checked={isChecked}
                        onChange={() => {
                          const newPerms = isChecked
                            ? currentPerms.filter((p: string) => p !== permission)
                            : [...currentPerms, permission]
                          updatePermissionsMutation.mutate({
                            id: selectedUser.id,
                            permissions: newPerms,
                          })
                        }}
                        disabled={updatePermissionsMutation.isPending}
                        className="form-checkbox rounded"
                      />
                      <span className={isChecked ? 'text-white' : 'text-gray-500'}>{name}</span>
                    </label>
                  )
                })}
                {Object.keys(PERMISSIONS).some((permission) => !selectedUser.admin_permissions?.includes(permission)) && (
                  <button
                    type="button"
                    onClick={() => updatePermissionsMutation.mutate({
                      id: selectedUser.id,
                      permissions: Object.keys(PERMISSIONS),
                    })}
                    disabled={updatePermissionsMutation.isPending}
                    className="text-xs text-purple-400 hover:text-purple-300 mt-1"
                  >
                    Mark all of them
                  </button>
                )}
              </div>
            ) : selectedUser.id === user?.id && (
              <div className="border border-midnight-purple/20 rounded-lg p-4">
                <div className="text-sm text-gray-300">Your Account</div>
                <div className="text-xs text-gray-500 mt-1">Only the owner of the website can change your permissions.</div>
              </div>
            ))}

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
              {/* The keyboard is in the panel under it, and stays there if nothing takes it */}
              <textarea
                autoFocus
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

      <ConfirmAction
        isOpen={signOutTarget !== null}
        onConfirm={() => { if (signOutTarget) signOutMutation.mutate(signOutTarget.id) }}
        onCancel={() => setSignOutTarget(null)}
        title="Sign Out Everywhere"
        message={`${signOutTarget?.discord_username} is signed out of every computer and phone. They can sign in again with Discord. To keep them out, ${hasRole(signOutTarget, 'admin') ? 'take away their admin role in the Discord server, and then ' : ''}ban them.`}
        confirmLabel="Sign out everywhere"
        isPending={signOutMutation.isPending}
      />

      {/* Delete Confirmation */}
      <ConfirmAction
        isOpen={deleteTarget !== null}
        onConfirm={() => {
          if (deleteTarget) deleteUserMutation.mutate(deleteTarget.id)
        }}
        onCancel={() => setDeleteTarget(null)}
        title="Delete User"
        message={canDelete ? `This deletes the data of ${deleteTarget?.discord_username} for good. It cannot be undone.`
          : deletion ? `${deleteTarget?.discord_username} cannot be deleted yet. This is still open:`
            : deletionQuery.isError ? `Could not read what is open: ${apiReason(deletionQuery.error, 'try again')}` : 'Looking for what is still open...'}
        confirmLabel="Delete"
        cancelLabel={canDelete ? 'Cancel' : 'Close'}
        variant="danger"
        requireConfirmText={canDelete ? 'DELETE' : undefined}
        isNotice={!canDelete}
        isPending={deleteUserMutation.isPending}
      >
        {deletion && <ul className="mt-4 space-y-2 list-disc list-inside text-sm text-gray-300">
          {canDelete ? whatDeletingDoes(deletion, !!deleteTarget?.is_banned).map((line) => <li key={line}>{line}</li>)
            : deletion.open.map((line) => <li key={line}><LinkedNumbers line={line} ids={deletion.orders} /></li>)}
        </ul>}
      </ConfirmAction>
    </>
  )
}

/** What the admin has to know before: the rules are in backend/app/services/accounts.py. */
function whatDeletingDoes({ has_history, balance, owes }: { has_history: boolean; balance: number; owes: number }, isBanned: boolean): string[] {
  return [
    'It takes out their name, picture, email, Battle.net tag, Discord ID and IP addresses, their characters, what they wrote, their applications, and their files and pictures. Of a review only its stars stay.',
    ...(has_history ? ['Their orders, the gold and the payouts stay as they are, under “Deleted user”.'] : []),
    ...(balance ? [`They lose the ${formatGold(balance)} of balance that they have left.`] : []),
    ...(owes ? [`The ${formatGold(owes)} that they owe as an affiliate is forgotten.`] : []),
    ...(isBanned ? ['The ban here goes with the account. The one of the Discord server stays.'] : []),
    'They are taken out of the Discord server, but Discord keeps what is there: their messages, the ones of the bot that name them, the tickets and the copies of the tickets. Delete those by hand. What the addon saved on the computer of somebody else stays there too.',
    'If they sign in again, they start as somebody new.',
  ]
}

function DetailField({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <span className="text-xs text-gray-400 uppercase tracking-wider">{label}</span>
      <div className="mt-1">{children}</div>
    </div>
  )
}
