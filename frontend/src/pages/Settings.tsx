import { useEffect, useRef, useState } from 'react'
import { useLocation } from 'react-router'
import { toast } from 'sonner'
import { useAuth } from '../context/AuthContext'
import { show } from '../hooks/useInPlace'
import { useNotificationsHere } from '../hooks/useNotificationsHere'
import { ABOUT_SPECIALTIES, authApi, NO_SPECIALTIES, SPECIALTIES, type User } from '../services/api'
import { hasRole } from '../services/api/auth'
import { ConfirmAction } from '../components/admin/shared/ConfirmAction'
import SavedCharacters from '../components/SavedCharacters'
import { SEO } from '../components/SEO'
import Field from '../components/ui/Field'
import { apiReason, cameNoAnswer } from '../utils/apiError'
import { GAME_ROLES } from '../utils/wow-constants'

const CARD = 'card p-4 sm:p-6 mb-6', TITLE = 'text-lg sm:text-xl font-bold mb-4'

/** Something that can be on: a tick with the whole row to press. */
function Tick({ name, about, isOn, onChange }: { name: string; about?: string; isOn: boolean; onChange: (isOn: boolean) => void }) {
  return (
    <label className="flex items-center gap-3 p-3 min-h-[44px] bg-midnight-deep rounded-lg cursor-pointer hover:bg-wow-accent/60 transition-colors">
      <input type="checkbox" className="w-5 h-5 shrink-0" checked={isOn} onChange={(e) => onChange(e.target.checked)} />
      <span className="min-w-0">
        <span className="block font-medium">{name}</span>
        {about && <span className="block text-sm text-gray-400">{about}</span>}
      </span>
    </label>
  )
}

export default function Settings() {
  const { user } = useAuth()
  return user && <SettingsForm key={user.id} user={user} />
}

/** It starts with what the account has, so it waits for it: what is empty here is taken off the account when it is saved. */
function SettingsForm({ user }: { user: User }) {
  const { refreshUser } = useAuth()
  const [email, setEmail] = useState(user.email || '')
  const [battleTag, setBattleTag] = useState(user.battle_tag || '')
  const [emailOrderUpdates, setEmailOrderUpdates] = useState(user.email_order_updates ?? true)
  const [selectedRoles, setSelectedRoles] = useState<string[]>(user.wow_roles || [])
  const [specialties, setSpecialties] = useState<string[]>([])
  const hasTouchedSpecialties = useRef(false)
  const specialtiesSection = useRef<HTMLElement>(null)
  const { hash } = useLocation()
  const [isSaving, setIsSaving] = useState(false)
  const [refusal, setRefusal] = useState<string | null>(null)

  // Also when it is read again after saving: /booster specialties can have changed it in Discord since
  useEffect(() => setSpecialties(user.said_specialties ?? []), [user.said_specialties])

  // The question of their panel sends them here
  useEffect(() => {
    if (hash !== '#specialties' || !specialtiesSection.current) return
    specialtiesSection.current.querySelector('input')?.focus({ preventScroll: true })
    show(specialtiesSection.current)
  }, [hash])

  /** Only what they changed here. For whoever was never asked, none of them is an answer too, but not of somebody who only came for their
   *  email, nor if they have given another one in Discord since. */
  const saveSpecialties = async () => {
    const said = user.said_specialties ?? []
    const isSame = specialties.length === said.length && specialties.every((one) => said.includes(one))
    const saysNone = user.said_specialties === null && (hasTouchedSpecialties.current || hash === '#specialties')
    if (isSame && (!saysNone || (await authApi.getMe()).data.said_specialties !== null)) return
    await authApi.saySpecialties(specialties)
  }

  const handleSave = async () => {
    setIsSaving(true)
    setRefusal(null)

    try {
      // Only what they changed: one of before can have another form, and it does not stop the rest from being saved
      await authApi.updateMe({
        ...(email.trim() !== (user.email ?? '') ? { email: email.trim() || null } : {}),
        ...(battleTag.trim() !== (user.battle_tag ?? '') ? { battle_tag: battleTag.trim() || null } : {}),
        email_order_updates: emailOrderUpdates,
        ...(isBooster ? { wow_roles: selectedRoles } : {}),
      })
      if (isBooster) await saveSpecialties()
      await refreshUser()
      toast.success('Settings saved')
    } catch (error) {
      console.error('Failed to save settings:', error)
      const failed = 'Failed to save settings. Please try again.'
      setRefusal(cameNoAnswer(error) ? failed : apiReason(error, failed))
    }

    setIsSaving(false)
  }

  const isBooster = hasRole(user, 'booster') || hasRole(user, 'admin')

  const toggleRole = (role: string) => {
    setSelectedRoles((prev) =>
      prev.includes(role) ? prev.filter((r) => r !== role) : [...prev, role]
    )
  }

  return (
    <div className="container mx-auto px-4 py-8 sm:py-12 max-w-2xl">
      <SEO
        title="Settings"
        description="Manage your Infinity Boost account settings."
        keywords="settings, account, profile"
        noIndex
      />
      <h1 className="text-2xl sm:text-3xl font-bold mb-6 sm:mb-8">Settings</h1>

      <section aria-labelledby="profile-title" className={CARD}>
        <h2 id="profile-title" className={TITLE}>Profile</h2>
        <div className="space-y-4">
          <dl>
            <dt className="text-sm font-medium mb-1">Discord Username</dt>
            <dd className="text-gray-300 break-words">{user.discord_username}</dd>
          </dl>
          <Field label="Email" optional>
            {(control) => <input {...control} type="email" className="input" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="your@email.com" />}
          </Field>
          <Field label="BattleTag" optional>
            {(control) => <input {...control} type="text" className="input" value={battleTag} onChange={(e) => setBattleTag(e.target.value)} placeholder="YourTag#1234" />}
          </Field>
        </div>
      </section>

      <section aria-labelledby="emails-title" className={CARD}>
        <h2 id="emails-title" className={TITLE}>Emails</h2>
        <Tick name="Order Updates" about="The changes of your orders, by email" isOn={emailOrderUpdates} onChange={setEmailOrderUpdates} />
        {!email && emailOrderUpdates && <p className="mt-3 text-sm text-yellow-400">Write your email above to get them.</p>}
      </section>

      {/* The next two are only for the boosters and the admins */}
      {isBooster && (
        <section aria-labelledby="roles-title" className={CARD}>
          <h2 id="roles-title" className={TITLE}>WoW Roles</h2>
          <p className="text-sm text-gray-400 mb-4">The roles that you play. Leaders and admins see them when they build a team.</p>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            {GAME_ROLES.map(({ value, label }) => <Tick key={value} name={label} isOn={selectedRoles.includes(value)} onChange={() => toggleRole(value)} />)}
          </div>
        </section>
      )}

      {isBooster && (
        <section
          ref={specialtiesSection}
          aria-labelledby="specialties-title"
          className={`scroll-mt-20 scroll-mb-4 ${CARD}`}
        >
          <h2 id="specialties-title" className={TITLE}>What You Boost</h2>
          <p className="text-sm text-gray-400 mb-4">{ABOUT_SPECIALTIES} {NO_SPECIALTIES}</p>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            {SPECIALTIES.map(({ value, label }) => (
              <Tick
                key={value} name={label} isOn={specialties.includes(value)}
                onChange={() => {
                  hasTouchedSpecialties.current = true
                  setSpecialties((prev) => prev.includes(value) ? prev.filter((one) => one !== value) : [...prev, value])
                }}
              />
            ))}
          </div>
        </section>
      )}

      {/* Save Button */}
      <div className="flex flex-wrap items-center gap-4">
        <button
          onClick={handleSave}
          disabled={isSaving}
          className="btn-primary w-full sm:w-auto"
        >
          {isSaving ? 'Saving...' : 'Save Changes'}
        </button>

        {refusal && <p role="alert" className="text-sm text-red-400">{refusal}</p>}
      </div>

      {/* Each one is saved with its own button */}
      <div className="mt-6">
        <SavedCharacters />
      </div>

      <NotificationsHere />
      <SignOutEverywhere />
    </div>
  )
}

/** What the box of every page offers (NotificationPrompt), and the way to stop it. */
function NotificationsHere() {
  const { state, turn } = useNotificationsHere()
  if (!state) return null
  const isOn = state === 'on'
  const press = () => {
    if (turn.isPending) return
    turn.mutate(!isOn, { onSuccess: (isDone) => { if (isDone) toast.success(isOn ? 'Notifications are off' : 'Notifications are on') } })
  }

  return (
    <section aria-labelledby="notifications-title" className={`mt-6 ${CARD}`}>
      <h2 id="notifications-title" className={TITLE}>Notifications of This Browser</h2>
      <p className="text-sm text-gray-400">
        {state === 'blocked' ? 'This browser blocks them for this website. Allow them in its settings, and then turn them on here.'
          : `What changes in your orders, also when this website is closed. They are ${state === 'not on yet' ? state : `${state} now`}.`}
      </p>
      {/* It is not disabled while it waits: the keyboard would lose it */}
      {state !== 'blocked' && (
        <button type="button" onClick={press} aria-disabled={turn.isPending} className={`btn-secondary mt-4 ${turn.isPending ? 'opacity-50 cursor-not-allowed' : ''}`}>
          {turn.isPending ? 'Saving...' : isOn ? 'Turn Off' : 'Turn On'}
        </button>
      )}
      {turn.data === false && state !== 'blocked' && !turn.isPending && (
        <p role="alert" className="mt-3 text-sm text-red-400">They could not be turned {turn.variables ? 'on' : 'off'}. Please try again.</p>
      )}
    </section>
  )
}

/** For a computer that is not theirs, or one that they lost. */
function SignOutEverywhere() {
  const { logoutEverywhere } = useAuth()
  const [isAsking, setIsAsking] = useState(false)
  const [isPending, setIsPending] = useState(false)
  const [refusal, setRefusal] = useState<string | null>(null)

  const signOut = async () => {
    setIsPending(true)
    setRefusal(null)
    try {
      await logoutEverywhere()  // this page is of nobody then
    } catch (error) {
      const failed = 'We could not sign you out everywhere. Please try again.'
      setRefusal(cameNoAnswer(error) ? failed : apiReason(error, failed))
      setIsPending(false)
      setIsAsking(false)
    }
  }

  return (
    <section aria-labelledby="sessions-title" className={`mt-6 ${CARD}`}>
      <h2 id="sessions-title" className={TITLE}>Where You Are Signed In</h2>
      <p className="text-sm text-gray-400 mb-4">
        If you left your account open on another computer or phone, sign out of all of them at once. It also stops the notifications of each browser.
      </p>
      <button type="button" onClick={() => setIsAsking(true)} className="btn-danger">
        Sign Out Everywhere
      </button>
      {refusal && <p role="alert" className="mt-3 text-sm text-red-400">{refusal}</p>}
      <ConfirmAction
        isOpen={isAsking}
        onConfirm={signOut}
        onCancel={() => setIsAsking(false)}
        title="Sign Out Everywhere"
        message="You will be signed out here and on every other computer and phone. You can sign in again with Discord."
        confirmLabel="Sign Out Everywhere"
        isPending={isPending}
      />
    </section>
  )
}
