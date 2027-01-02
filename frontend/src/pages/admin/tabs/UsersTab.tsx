import Avatar from '../../../components/Avatar'
import { LinkedNumbers } from '../../../components/admin/OrderLink'
import PageHead from '../../../components/admin/PageHead'
import { formatDate, formatGold } from '../../../utils/format'
import { useState, useMemo, useEffect } from 'react'
import { useSearchParams } from 'react-router'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useAuth } from '../../../context/AuthContext'
import { useAdvertiserTierName } from '../../../hooks/useConfig'
import { adminApi, SPECIALTIES, User } from '../../../services/api'
import { hasPermission, hasRole } from '../../../services/api/auth'
import { DataTable, type Column, DetailRow, SlidePanel, ConfirmAction, useToast } from '../../../components/admin/shared'
import { apiReason, cameNoAnswer } from '../../../utils/apiError'
import { PERMISSION_NOTES, PERMISSIONS, paysThemselves, whoGives } from '../../../utils/permissions'
import { TIER_COLORS, stateOf } from '../../../utils/status'
import Field from '../../../components/ui/Field'
import StatusBadge from '../../../components/ui/StatusBadge'

const ROLE_BADGE: Record<string, string> = {
  admin: 'bg-red-500/20 text-red-400',
  booster: 'bg-blue-500/20 text-blue-400',
  advertiser: 'bg-purple-500/20 text-purple-400',
  customer: 'bg-gray-500/20 text-gray-400',
}

const capital = (word: string) => word.charAt(0).toUpperCase() + word.slice(1)

/** What somebody is here. Everybody is a customer, so it is only said of who is nothing else. */
const rolesOf = (one: User): string[] => {
  const others = (one.roles || [one.role]).filter((role) => role !== 'customer')
  return others.length ? others : ['customer']
}
const Roles = ({ of }: { of: User }) => (
  <div className="flex flex-wrap gap-1">
    {of.is_owner && <span className="px-2 py-0.5 rounded text-xs font-medium bg-wow-gold/20 text-wow-gold">Owner</span>}
    {rolesOf(of).map((role) => <span key={role} className={`px-2 py-0.5 rounded text-xs font-medium ${ROLE_BADGE[role] || ROLE_BADGE.customer}`}>{capital(role)}</span>)}
  </div>
)

/** Whoever can take an order, or took one before. */
const boosts = (one: User) => hasRole(one, 'booster') || hasRole(one, 'admin') || one.total_completed > 0

const stateOfUser = ({ is_banned }: User) => (is_banned ? 'banned' : 'active')

const ROLE_OPTIONS = ['admin', 'booster', 'advertiser', 'customer'] as const

const TIER_OPTIONS = ['bronze', 'silver', 'gold', 'platinum', 'diamond'] as const

export default function UsersTab() {
  const { user, isAuthenticated } = useAuth()
  const queryClient = useQueryClient()
  const { addToast } = useToast()
  const tierName = useAdvertiserTierName()

  const [roleFilter, setRoleFilter] = useState<string>('')
  const [selectedUser, setSelectedUser] = useState<User | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<User | null>(null)
  const [banTarget, setBanTarget] = useState<User | null>(null)
  const [banReason, setBanReason] = useState('')
  const [signOutTarget, setSignOutTarget] = useState<User | null>(null)
  const [debtor, setDebtor] = useState<User | null>(null)
  const [forgivenWhy, setForgivenWhy] = useState('')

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
      closeBan()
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
    onError: (error: unknown, variables) => {
      addToast({ type: 'error', title: variables.ban ? 'Failed to ban the user' : 'Failed to unban the user', message: apiReason(error, 'Try again.') })
    },
  })

  const signOutMutation = useMutation({
    mutationFn: (id: string) => adminApi.signOut(id),
    onSuccess: ({ data }) => addToast({ type: 'success', title: 'Signed out', message: data.message }),
    onError: (error: unknown) => addToast({ type: 'error', title: 'Failed to sign them out', message: apiReason(error, 'Try again.') }),
    onSettled: () => setSignOutTarget(null),
  })

  const closeDebt = () => {
    setDebtor(null)
    setForgivenWhy('')
  }
  const forgiveMutation = useMutation({
    mutationFn: ({ id, owes, reason }: { id: string; name: string; owes: number; reason: string }) => adminApi.forgiveDebt(id, { owes, reason }),
    onSuccess: ({ data }, { name }) => addToast({ type: 'success', title: `Debt of ${formatGold(data.forgiven)} forgiven`, message: `${name} owes nothing now` }),
    onError: (error: unknown) => addToast({
      type: 'error', title: cameNoAnswer(error) ? 'It may be forgiven already' : 'Failed to forgive the debt', message: apiReason(error, 'Look at what they owe before you try again.'),
    }),
    // A commission can have paid a part of it meanwhile, or another admin have forgiven it: the panel says what there is now. The question stays,
    // with its reason, only while it is about what they owe
    onSettled: async (_answer, error, { id, owes }) => {
      await queryClient.invalidateQueries({ queryKey: ['admin-users'] })
      const now = queryClient.getQueryData<User[]>(['admin-users'])?.find((one) => one.id === id)
      setSelectedUser((open) => (open?.id === id && now ? { ...open, affiliate: now.affiliate } : open))
      if (!error || now?.affiliate?.owes !== owes) closeDebt()
    },
  })

  const closeBan = () => {
    setBanTarget(null)
    setBanReason('')
  }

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
      addToast({ type: 'error', title: 'Failed to delete the user', message: apiReason(error, 'Try again.') })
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
        : { type: 'success', title: 'Roles updated' })
      if (data.has_gold) addToast({ type: 'warning', title: 'They still have gold', message: data.has_gold })
      if (selectedUser && selectedUser.id === variables.id) {
        setSelectedUser((prev) =>
          prev ? { ...prev, roles: variables.roles } : null,
        )
      }
    },
    onError: (err: unknown) => {
      addToast({ type: 'error', title: 'Failed to update the roles', message: apiReason(err, 'Try again.') })
    },
  })

  const updateTierMutation = useMutation({
    mutationFn: ({ id, advertiser_tier }: { id: string; advertiser_tier: string }) =>
      adminApi.overrideTier(id, advertiser_tier, 'Admin override from user management'),
    onSuccess: (_data, variables) => {
      queryClient.invalidateQueries({ queryKey: ['admin-users'] })
      addToast({ type: 'success', title: `Advertiser tier changed to ${tierName(variables.advertiser_tier)}` })
      if (selectedUser && selectedUser.id === variables.id) {
        setSelectedUser((prev) =>
          prev ? { ...prev, advertiser_tier: variables.advertiser_tier as User['advertiser_tier'] } : null,
        )
      }
    },
    onError: (err: any) => {
      addToast({ type: 'error', title: 'Failed to change the tier', message: apiReason(err, 'Try again.') })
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
      addToast({ type: 'error', title: 'Failed to update the permissions', message: apiReason(err, 'Try again.') })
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
      addToast({ type: 'error', title: 'Failed to update what they boost', message: apiReason(err, 'Try again.') })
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
              {!u.is_guild_member && <span className="text-xs text-yellow-400">Not in the Discord server</span>}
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
        render: (u) => <Roles of={u} />,
        csvValue: (u) => [u.is_owner && 'Owner', ...rolesOf(u).map(capital)].filter(Boolean).join(', '),
      },
      {
        key: 'is_banned',
        header: 'Status',
        render: (u) => <StatusBadge kind="user" status={stateOfUser(u)} />,
        csvValue: (u) => stateOf('user', stateOfUser(u)).label,
      },
      {
        key: 'created_at',
        header: 'Joined',
        sortable: true,
        render: (u) => <span className="text-gray-400 text-sm whitespace-nowrap">{formatDate(u.created_at)}</span>,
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
          <input type="checkbox" checked disabled />
          Customer
        </label>
        {['booster', 'advertiser'].map(role => (
          <label key={role} className="flex items-center gap-1.5 text-sm text-gray-300 cursor-pointer">
            <input
              type="checkbox"
              checked={selectedUserRoles.includes(role)}
              onChange={() => toggleRole(role)}
              disabled={updateUserRolesMutation.isPending}
            />
            {capital(role)}
          </label>
        ))}
        <label className="flex items-center gap-1.5 text-sm text-gray-500 cursor-not-allowed">
          <input
            type="checkbox"
            checked={selectedUserRoles.includes('admin')}
            disabled
            aria-describedby="admin-role-hint"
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
        className={`${selectedUser.is_banned ? 'btn-secondary' : 'btn-danger'} text-sm`}
      >
        {selectedUser.is_banned ? 'Unban User' : 'Ban User'}
      </button>}

      {/* The owner does it from Settings for themselves */}
      {isOwner && !selectedUser.is_owner && <button
        type="button"
        onClick={() => setSignOutTarget(selectedUser)}
        className="btn-secondary text-sm"
      >
        Sign Out Everywhere
      </button>}

      {!selectedUser.is_owner && <button
        type="button"
        onClick={() => setDeleteTarget(selectedUser)}
        className="btn-danger text-sm ml-auto"
      >
        Delete User
      </button>}
    </div>
  )

  return (
    <div className="space-y-4 sm:space-y-6">
      <PageHead>
        <select value={roleFilter} onChange={(e) => setRoleFilter(e.target.value)} aria-label="Role" className="select text-sm w-full sm:w-40">
          <option value="">All Roles</option>
          {ROLE_OPTIONS.map((role) => <option key={role} value={role}>{capital(role)}</option>)}
        </select>
      </PageHead>

      <div className="card p-4 sm:p-6">
        <DataTable<User>
          columns={columns}
          data={filteredUsers}
          isLoading={isLoading}
          from={{ query: usersQuery, what: 'the users' }}
          searchPlaceholder="Search by name or Discord ID..."
          searchKeys={['discord_username', 'discord_id']}
          onRowClick={setSelectedUser}
          emptyMessage="No users yet"
          isFiltered={!!roleFilter}
          onClear={() => setRoleFilter('')}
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

            <div className="space-y-3">
              <DetailRow label="Roles"><Roles of={selectedUser} /></DetailRow>
              <DetailRow label="Status"><StatusBadge kind="user" status={stateOfUser(selectedUser)} /></DetailRow>
              <DetailRow label="In the Discord Server" value={selectedUser.is_guild_member ? 'Yes' : 'No'} className={selectedUser.is_guild_member ? undefined : 'text-yellow-400'} />
              {boosts(selectedUser) && (
                <>
                  <DetailRow label="Available" value={selectedUser.is_available ? 'Yes' : 'No'} />
                  <DetailRow label="Completed as a Booster" value={String(selectedUser.total_completed)} />
                  {selectedUser.average_rating != null && <DetailRow label="Average Rating" value={selectedUser.average_rating.toFixed(1)} gold />}
                </>
              )}
              {selectedUser.battle_tag && <DetailRow label="BattleTag" value={selectedUser.battle_tag} />}
              {selectedUser.email && <DetailRow label="Email" value={selectedUser.email} />}
              <DetailRow label="Joined" value={formatDate(selectedUser.created_at)} />
              {selectedUser.referral_code && <DetailRow label="Referral Code" value={selectedUser.referral_code} mono />}
              {selectedUser.affiliate && (
                <>
                  <DetailRow label="Affiliate Balance" value={formatGold(selectedUser.affiliate.balance)} gold />
                  {selectedUser.affiliate.owes > 0 && (
                    <p className="text-sm text-red-400">
                      Owes {formatGold(selectedUser.affiliate.owes)}, of commissions that were taken back after they had used them. It comes off their next ones.
                    </p>
                  )}
                  {selectedUser.affiliate.owes > 0 && (!hasPermission(user, 'MANAGE_PAYMENTS') ? (
                    <p className="text-sm text-gray-400">An admin who has Manage Payments too can forgive it here. {whoGives('MANAGE_PAYMENTS')}</p>
                  ) : paysThemselves(user, selectedUser.id) ? (
                    <p className="text-sm text-gray-400">Another admin who has Manage Payments too can forgive it here.</p>
                  ) : (
                    <button type="button" onClick={() => setDebtor(selectedUser)} className="btn-secondary text-sm">Forgive Debt</button>
                  ))}
                </>
              )}
            </div>

            {/* Advertiser Tier Override */}
            {hasRole(selectedUser, 'advertiser') && (
              <div className="border border-midnight-purple/20 rounded-lg p-4 space-y-3">
                <div className="flex items-center justify-between gap-3">
                  <span className="text-sm font-semibold text-gray-300 shrink-0">Advertiser Tier</span>
                  <span className={`px-2 py-0.5 rounded text-xs font-medium min-w-0 break-words ${TIER_COLORS[selectedUser.advertiser_tier] || TIER_COLORS.bronze}`}>
                    {tierName(selectedUser.advertiser_tier)}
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
                    aria-label="Advertiser Tier"
                    className="select text-sm flex-1"
                  >
                    {TIER_OPTIONS.map((t) => (
                      <option key={t} value={t}>
                        {tierName(t)}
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
                  const note = PERMISSION_NOTES[permission]
                  return (
                    <div key={permission}>
                      <label className="flex items-center gap-2 cursor-pointer text-sm">
                        <input
                          type="checkbox"
                          checked={isChecked}
                          aria-describedby={note && `note-${permission}`}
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
                        />
                        <span className={isChecked ? 'text-white' : 'text-gray-500'}>{name}</span>
                      </label>
                      {note && <p id={`note-${permission}`} className="text-xs text-gray-400 mt-1">{note}</p>}
                    </div>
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

      <ConfirmAction
        isOpen={banTarget !== null}
        onConfirm={() => { if (banTarget) banUserMutation.mutate({ id: banTarget.id, ban: true, reason: banReason || undefined }) }}
        onCancel={closeBan}
        title="Ban User"
        message={`This signs ${banTarget?.discord_username} out, blocks them from the website and bans them from the Discord server.`}
        confirmLabel="Ban User"
        isPending={banUserMutation.isPending}
      >
        <div className="mt-4">
          <Field label="Reason" optional hint="Only the admins read it, here and in the audit log of the Discord server.">
            {(control) => <textarea {...control} value={banReason} onChange={(e) => setBanReason(e.target.value)} maxLength={500} rows={3} className="input w-full resize-none" />}
          </Field>
        </div>
      </ConfirmAction>

      <ConfirmAction
        isOpen={signOutTarget !== null}
        onConfirm={() => { if (signOutTarget) signOutMutation.mutate(signOutTarget.id) }}
        onCancel={() => setSignOutTarget(null)}
        title="Sign Out Everywhere"
        message={`${signOutTarget?.discord_username} is signed out of every computer and phone. They can sign in again with Discord. To keep them out, ${hasRole(signOutTarget, 'admin') ? 'take away their admin role in the Discord server, and then ' : ''}ban them.`}
        confirmLabel="Sign Out Everywhere"
        isPending={signOutMutation.isPending}
      />

      <ConfirmAction
        isOpen={debtor !== null}
        onConfirm={() => {
          if (debtor?.affiliate) forgiveMutation.mutate({ id: debtor.id, name: debtor.discord_username, owes: debtor.affiliate.owes, reason: forgivenWhy.trim() })
        }}
        onCancel={closeDebt}
        title="Forgive Debt?"
        message={`${debtor?.discord_username} owes ${formatGold(debtor?.affiliate?.owes ?? 0)} as an affiliate. This clears the whole debt, and they keep their next commissions. They are told, and read the reason. This cannot be undone.`}
        confirmLabel="Forgive Debt"
        variant="warning"
        isReady={!!forgivenWhy.trim()}
        isPending={forgiveMutation.isPending}
      >
        <div className="mt-4">
          <Field label="Reason" required hint="It goes to the Audit Log too.">
            {(control) => <textarea {...control} value={forgivenWhy} onChange={(e) => setForgivenWhy(e.target.value)} maxLength={500} rows={3} className="input w-full resize-none" />}
          </Field>
        </div>
      </ConfirmAction>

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
    </div>
  )
}

/** What the admin has to know before: the rules are in backend/app/services/accounts.py. */
function whatDeletingDoes({ has_history, balance }: { has_history: boolean; balance: number }, isBanned: boolean): string[] {
  return [
    'It takes out their name, picture, email, Battle.net tag, Discord ID and IP addresses, their characters, what they wrote, their applications, and their files and pictures. Of a review only its stars stay.',
    ...(has_history ? ['Their orders, the gold and the payouts stay as they are, under “Deleted user”.'] : []),
    ...(balance ? [`They lose the ${formatGold(balance)} of balance that they have left.`] : []),
    ...(isBanned ? ['The ban here goes with the account. The one of the Discord server stays.'] : []),
    'They are taken out of the Discord server, but Discord keeps what is there: their messages, the ones of the bot that name them, the tickets and the copies of the tickets. Delete those by hand. What the addon saved on the computer of somebody else stays there too.',
    'If they sign in again, they start as somebody new.',
  ]
}
