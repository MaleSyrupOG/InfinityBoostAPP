import { useEffect, useRef, useState } from 'react'
import { useLocation } from 'react-router'
import { useAuth } from '../context/AuthContext'
import { show } from '../hooks/useInPlace'
import { ABOUT_SPECIALTIES, authApi, NO_SPECIALTIES, SPECIALTIES, type User } from '../services/api'
import { hasRole } from '../services/api/auth'
import InfinityLoader from '../components/InfinityLoader'
import { SEO } from '../components/SEO'
import { GAME_ROLES } from '../utils/wow-constants'

export default function Settings() {
  const { user, isLoading, isUnread } = useAuth()

  if (isUnread) return null  // the website says it over the page
  if (!user) {
    return (
      <div className="container mx-auto px-4 py-8">
        {isLoading ? <InfinityLoader /> : <p className="text-gray-400">Please log in to access settings.</p>}
      </div>
    )
  }
  return <SettingsForm key={user.id} user={user} />
}

/** It starts with what the account has, so it waits for it: what is empty here is taken off the account when it is saved. */
function SettingsForm({ user }: { user: User }) {
  const { refreshUser } = useAuth()
  const [email, setEmail] = useState(user.email || '')
  const [battleTag, setBattleTag] = useState(user.battle_tag || '')
  const [emailOrderUpdates, setEmailOrderUpdates] = useState(user.email_order_updates ?? true)
  const [emailMarketing, setEmailMarketing] = useState(user.email_marketing ?? false)
  const [selectedRoles, setSelectedRoles] = useState<string[]>(user.wow_roles || [])
  const [specialties, setSpecialties] = useState<string[]>([])
  const hasTouchedSpecialties = useRef(false)
  const specialtiesSection = useRef<HTMLElement>(null)
  const { hash } = useLocation()
  const [isSaving, setIsSaving] = useState(false)
  const [saveMessage, setSaveMessage] = useState<{ type: 'success' | 'error'; text: string } | null>(null)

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
    setSaveMessage(null)

    try {
      await authApi.updateMe({
        email: email.trim() || null,
        battle_tag: battleTag.trim() || null,
        email_order_updates: emailOrderUpdates,
        email_marketing: emailMarketing,
        ...(isBooster ? { wow_roles: selectedRoles } : {}),
      })
      if (isBooster) await saveSpecialties()
      await refreshUser()
      setSaveMessage({ type: 'success', text: 'Settings saved successfully!' })
    } catch (error) {
      console.error('Failed to save settings:', error)
      setSaveMessage({ type: 'error', text: 'Failed to save settings. Please try again.' })
    }

    setIsSaving(false)
    setTimeout(() => setSaveMessage(null), 3000)
  }

  const isBooster = hasRole(user, 'booster') || hasRole(user, 'admin')

  const toggleRole = (role: string) => {
    setSelectedRoles((prev) =>
      prev.includes(role) ? prev.filter((r) => r !== role) : [...prev, role]
    )
  }

  return (
    <div className="container mx-auto px-4 py-8 max-w-2xl">
      <SEO
        title="Settings"
        description="Manage your Infinity Boost account settings."
        keywords="settings, account, profile"
        noIndex
      />
      <h1 className="text-2xl font-bold text-wow-gold mb-8">Settings</h1>

      {/* Profile Section */}
      <div className="bg-wow-card border border-midnight-purple/30 rounded-lg p-6 mb-6">
        <h2 className="text-lg font-semibold text-white mb-4">Profile</h2>

        <div className="space-y-4">
          <div>
            <label className="block text-sm text-gray-400 mb-1">Discord Username</label>
            <input
              type="text"
              value={user.discord_username}
              disabled
              className="w-full bg-wow-darker border border-midnight-purple/30 rounded px-3 py-2 text-gray-500 cursor-not-allowed"
            />
          </div>

          <div>
            <label className="block text-sm text-gray-400 mb-1">Email Address</label>
            <input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="your@email.com"
              className="w-full bg-wow-darker border border-midnight-purple/30 rounded px-3 py-2 text-white focus:border-wow-gold focus:outline-none"
            />
            <p className="text-xs text-gray-500 mt-1">Used for order notifications and updates</p>
          </div>

          <div>
            <label className="block text-sm text-gray-400 mb-1">Battle Tag</label>
            <input
              type="text"
              value={battleTag}
              onChange={(e) => setBattleTag(e.target.value)}
              placeholder="YourTag#1234"
              className="w-full bg-wow-darker border border-midnight-purple/30 rounded px-3 py-2 text-white focus:border-wow-gold focus:outline-none"
            />
          </div>
        </div>
      </div>

      {/* Email Notifications Section */}
      <div className="bg-wow-card border border-midnight-purple/30 rounded-lg p-6 mb-6">
        <h2 className="text-lg font-semibold text-white mb-4">Email Notifications</h2>
        <p className="text-sm text-gray-400 mb-4">
          Choose which emails you'd like to receive. You'll always get important account-related emails.
        </p>

        <div className="space-y-4">
          <label className="flex items-center justify-between p-3 bg-wow-darker rounded-lg cursor-pointer hover:bg-wow-darker/80 transition-colors">
            <div>
              <p className="text-white font-medium">Order Updates</p>
              <p className="text-sm text-gray-400">Get notified when your order status changes</p>
            </div>
            <div className="relative">
              <input
                type="checkbox"
                checked={emailOrderUpdates}
                onChange={(e) => setEmailOrderUpdates(e.target.checked)}
                className="sr-only peer"
              />
              <div className="w-11 h-6 bg-gray-600 peer-focus:outline-none rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:rounded-full after:h-5 after:w-5 after:transition-all peer-checked:bg-wow-gold"></div>
            </div>
          </label>

          <label className="flex items-center justify-between p-3 bg-wow-darker rounded-lg cursor-pointer hover:bg-wow-darker/80 transition-colors">
            <div>
              <p className="text-white font-medium">Marketing & Promotions</p>
              <p className="text-sm text-gray-400">Receive news about sales, events, and special offers</p>
            </div>
            <div className="relative">
              <input
                type="checkbox"
                checked={emailMarketing}
                onChange={(e) => setEmailMarketing(e.target.checked)}
                className="sr-only peer"
              />
              <div className="w-11 h-6 bg-gray-600 peer-focus:outline-none rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:rounded-full after:h-5 after:w-5 after:transition-all peer-checked:bg-wow-gold"></div>
            </div>
          </label>
        </div>

        {!email && (
          <div className="mt-4 p-3 bg-yellow-500/10 border border-yellow-500/30 rounded-lg">
            <p className="text-sm text-yellow-400">
              Add an email address above to receive email notifications.
            </p>
          </div>
        )}
      </div>

      {/* WoW Roles Section (booster/admin only) */}
      {isBooster && (
        <div className="bg-wow-card border border-midnight-purple/30 rounded-lg p-6 mb-6">
          <h2 className="text-lg font-semibold text-white mb-4">WoW Roles</h2>
          <p className="text-sm text-gray-400 mb-4">
            Select your preferred WoW roles. This helps match you with the orders of a team.
          </p>

          <div className="grid grid-cols-2 gap-3">
            {GAME_ROLES.map((opt) => (
              <label
                key={opt.value}
                className="flex items-center gap-3 p-3 bg-wow-darker rounded-lg cursor-pointer hover:bg-wow-darker/80 transition-colors"
              >
                <input
                  type="checkbox"
                  checked={selectedRoles.includes(opt.value)}
                  onChange={() => toggleRole(opt.value)}
                  className="w-4 h-4 rounded border-gray-600 bg-gray-700 text-wow-gold focus:ring-wow-gold focus:ring-offset-0"
                />
                <span className="text-white font-medium">{opt.label}</span>
              </label>
            ))}
          </div>
        </div>
      )}

      {/* What they boost (booster/admin only) */}
      {isBooster && (
        <section
          ref={specialtiesSection}
          aria-labelledby="specialties-title"
          className="scroll-mt-20 scroll-mb-4 bg-wow-card border border-midnight-purple/30 rounded-lg p-6 mb-6"
        >
          <h2 id="specialties-title" className="text-lg font-semibold text-white mb-4">What You Boost</h2>
          <p className="text-sm text-gray-400 mb-4">{ABOUT_SPECIALTIES} {NO_SPECIALTIES}</p>

          <div className="grid grid-cols-2 gap-3">
            {SPECIALTIES.map((opt) => (
              <label
                key={opt.value}
                className="flex items-center gap-3 p-3 bg-wow-darker rounded-lg cursor-pointer hover:bg-wow-darker/80 transition-colors"
              >
                <input
                  type="checkbox"
                  checked={specialties.includes(opt.value)}
                  onChange={() => {
                    hasTouchedSpecialties.current = true
                    setSpecialties((prev) => prev.includes(opt.value) ? prev.filter((one) => one !== opt.value) : [...prev, opt.value])
                  }}
                  className="w-4 h-4 shrink-0 rounded border-gray-600 bg-gray-700 text-wow-gold focus:ring-wow-gold focus:ring-offset-0"
                />
                <span className="text-white font-medium">{opt.label}</span>
              </label>
            ))}
          </div>
        </section>
      )}

      {/* Save Button */}
      <div className="flex items-center gap-4">
        <button
          onClick={handleSave}
          disabled={isSaving}
          className="btn-primary px-6 py-2 disabled:opacity-50"
        >
          {isSaving ? 'Saving...' : 'Save Changes'}
        </button>

        {saveMessage && (
          <p className={`text-sm ${saveMessage.type === 'success' ? 'text-green-400' : 'text-red-400'}`}>
            {saveMessage.text}
          </p>
        )}
      </div>
    </div>
  )
}
