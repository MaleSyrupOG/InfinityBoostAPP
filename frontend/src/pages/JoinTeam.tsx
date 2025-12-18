import { useState, useEffect } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { useAuth } from '../context/AuthContext'
import { boosterApplicationsApi, CreateBoosterApplication } from '../services/api'

const specialtyOptions = [
  { value: 'mythic_plus', label: 'Mythic+ Dungeons' },
  { value: 'raid', label: 'Raid Boosts' },
  { value: 'pvp', label: 'PvP Services' },
  { value: 'leveling', label: 'Leveling' },
  { value: 'achievement', label: 'Achievements' },
]

const regionOptions = [
  { value: 'EU', label: 'Europe (EU)' },
  { value: 'US', label: 'Americas (US)' },
  { value: 'KR', label: 'Korea (KR)' },
  { value: 'TW', label: 'Taiwan (TW)' },
]

const paymentOptions = [
  { value: 'trade', label: 'Direct Trade' },
  { value: 'mail', label: 'In-game Mail' },
  { value: 'auction', label: 'Auction House' },
]

function JoinTeam() {
  const { user, isAuthenticated } = useAuth()
  const [submitted, setSubmitted] = useState(false)
  const [formData, setFormData] = useState<CreateBoosterApplication>({
    discord_id: '',
    discord_username: '',
    character_name: '',
    character_realm: '',
    region: 'EU',
    experience_description: '',
    specialties: [],
    hours_per_week: 10,
    raiderio_url: '',
    warcraftlogs_url: '',
    payment_preference: 'trade',
  })

  // Pre-fill Discord info if logged in
  useEffect(() => {
    if (user) {
      setFormData(prev => ({
        ...prev,
        discord_id: user.discord_id,
        discord_username: user.discord_username,
      }))
    }
  }, [user])

  // Check if user already applied
  const { data: statusCheck } = useQuery({
    queryKey: ['application-status', formData.discord_id],
    queryFn: () => boosterApplicationsApi.checkStatus(formData.discord_id),
    enabled: !!formData.discord_id,
  })

  const submitMutation = useMutation({
    mutationFn: (data: CreateBoosterApplication) => boosterApplicationsApi.submit(data),
    onSuccess: () => {
      setSubmitted(true)
    },
  })

  const handleSpecialtyChange = (specialty: string) => {
    setFormData(prev => ({
      ...prev,
      specialties: prev.specialties.includes(specialty)
        ? prev.specialties.filter(s => s !== specialty)
        : [...prev.specialties, specialty],
    }))
  }

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()

    // Validation
    if (!formData.discord_id || !formData.discord_username) {
      alert('Please provide your Discord information')
      return
    }
    if (formData.specialties.length === 0) {
      alert('Please select at least one specialty')
      return
    }
    if (formData.experience_description.length < 20) {
      alert('Please provide more details about your experience')
      return
    }

    submitMutation.mutate(formData)
  }

  // Already applied - show status
  if (statusCheck?.data?.has_applied) {
    const statusColors = {
      pending: 'text-yellow-400',
      reviewing: 'text-blue-400',
      approved: 'text-green-400',
      rejected: 'text-red-400',
    }
    const status = statusCheck.data.status || 'pending'

    return (
      <div className="py-12 sm:py-20">
        <div className="container mx-auto px-4 max-w-2xl text-center">
          <div className="card p-8">
            <h1 className="text-2xl sm:text-3xl font-bold text-wow-gold mb-4">
              Application Submitted
            </h1>
            <p className="text-gray-300 mb-6">
              You have already submitted an application.
            </p>
            <div className="bg-wow-dark/50 rounded-lg p-4 mb-6">
              <p className="text-gray-400 mb-2">Current Status:</p>
              <p className={`text-xl font-bold capitalize ${statusColors[status]}`}>
                {status}
              </p>
              {statusCheck.data.applied_at && (
                <p className="text-gray-500 text-sm mt-2">
                  Applied on {new Date(statusCheck.data.applied_at).toLocaleDateString()}
                </p>
              )}
            </div>
            {status === 'pending' && (
              <p className="text-gray-400">
                Our team is reviewing your application. You'll receive a Discord DM when there's an update.
              </p>
            )}
            {status === 'approved' && (
              <p className="text-green-400">
                Congratulations! Check your Discord DMs for next steps.
              </p>
            )}
            {status === 'rejected' && (
              <p className="text-gray-400">
                Unfortunately, your application was not approved at this time. You may reapply in the future.
              </p>
            )}
          </div>
        </div>
      </div>
    )
  }

  // Success state
  if (submitted) {
    return (
      <div className="py-12 sm:py-20">
        <div className="container mx-auto px-4 max-w-2xl text-center">
          <div className="card p-8">
            <div className="text-6xl mb-6">🎉</div>
            <h1 className="text-2xl sm:text-3xl font-bold text-wow-gold mb-4">
              Application Submitted!
            </h1>
            <p className="text-gray-300 mb-6">
              Thank you for applying to join our boosting team!
            </p>
            <div className="bg-wow-dark/50 rounded-lg p-4 text-left">
              <h3 className="font-semibold text-wow-gold mb-2">What happens next?</h3>
              <ul className="text-gray-400 space-y-2">
                <li>1. Our team will review your application</li>
                <li>2. You'll receive a Discord DM with the result</li>
                <li>3. If approved, you'll get the Booster role and a welcome guide</li>
              </ul>
            </div>
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="py-8 sm:py-12">
      <div className="container mx-auto px-4 max-w-4xl">
        {/* Hero Section */}
        <div className="text-center mb-8 sm:mb-12">
          <h1 className="text-3xl sm:text-4xl lg:text-5xl font-bold text-wow-gold mb-4">
            Join Our Team
          </h1>
          <p className="text-gray-300 text-lg max-w-2xl mx-auto">
            Become a booster and earn gold while helping players achieve their goals in World of Warcraft.
          </p>
        </div>

        {/* Benefits */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 mb-8 sm:mb-12">
          <div className="card p-4 text-center">
            <div className="text-3xl mb-2">💰</div>
            <h3 className="font-semibold text-wow-gold">70% Commission</h3>
            <p className="text-gray-400 text-sm">Keep 70% of every order you complete</p>
          </div>
          <div className="card p-4 text-center">
            <div className="text-3xl mb-2">🕐</div>
            <h3 className="font-semibold text-wow-gold">Flexible Hours</h3>
            <p className="text-gray-400 text-sm">Work when you want, pick orders you like</p>
          </div>
          <div className="card p-4 text-center">
            <div className="text-3xl mb-2">🏆</div>
            <h3 className="font-semibold text-wow-gold">Grow Your Rep</h3>
            <p className="text-gray-400 text-sm">Build ratings and become a top booster</p>
          </div>
        </div>

        {/* Application Form */}
        <div className="card p-6 sm:p-8">
          <h2 className="text-xl sm:text-2xl font-bold text-wow-gold mb-6">
            Booster Application
          </h2>

          <form onSubmit={handleSubmit} className="space-y-6">
            {/* Discord Info */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label className="block text-gray-300 mb-2">Discord Username *</label>
                <input
                  type="text"
                  value={formData.discord_username}
                  onChange={e => setFormData({ ...formData, discord_username: e.target.value })}
                  className="input w-full"
                  placeholder="YourName#1234"
                  required
                  disabled={isAuthenticated}
                />
                {isAuthenticated && (
                  <p className="text-gray-500 text-xs mt-1">Auto-filled from your login</p>
                )}
              </div>
              <div>
                <label className="block text-gray-300 mb-2">Discord ID *</label>
                <input
                  type="text"
                  value={formData.discord_id}
                  onChange={e => setFormData({ ...formData, discord_id: e.target.value })}
                  className="input w-full"
                  placeholder="123456789012345678"
                  required
                  disabled={isAuthenticated}
                />
                {!isAuthenticated && (
                  <p className="text-gray-500 text-xs mt-1">
                    Enable Developer Mode in Discord, right-click your name, Copy ID
                  </p>
                )}
              </div>
            </div>

            {/* Character Info */}
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
              <div>
                <label className="block text-gray-300 mb-2">Main Character *</label>
                <input
                  type="text"
                  value={formData.character_name}
                  onChange={e => setFormData({ ...formData, character_name: e.target.value })}
                  className="input w-full"
                  placeholder="Character name"
                  required
                />
              </div>
              <div>
                <label className="block text-gray-300 mb-2">Realm *</label>
                <input
                  type="text"
                  value={formData.character_realm}
                  onChange={e => setFormData({ ...formData, character_realm: e.target.value })}
                  className="input w-full"
                  placeholder="e.g., Illidan"
                  required
                />
              </div>
              <div>
                <label className="block text-gray-300 mb-2">Region *</label>
                <select
                  value={formData.region}
                  onChange={e => setFormData({ ...formData, region: e.target.value })}
                  className="input w-full"
                  required
                >
                  {regionOptions.map(opt => (
                    <option key={opt.value} value={opt.value}>{opt.label}</option>
                  ))}
                </select>
              </div>
            </div>

            {/* Specialties */}
            <div>
              <label className="block text-gray-300 mb-2">Specialties * (select all that apply)</label>
              <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3">
                {specialtyOptions.map(opt => (
                  <label
                    key={opt.value}
                    className={`flex items-center justify-center p-3 rounded-lg cursor-pointer border transition-colors ${
                      formData.specialties.includes(opt.value)
                        ? 'border-wow-gold bg-wow-gold/20 text-wow-gold'
                        : 'border-gray-700 bg-wow-dark hover:border-gray-600'
                    }`}
                  >
                    <input
                      type="checkbox"
                      checked={formData.specialties.includes(opt.value)}
                      onChange={() => handleSpecialtyChange(opt.value)}
                      className="sr-only"
                    />
                    <span className="text-sm text-center">{opt.label}</span>
                  </label>
                ))}
              </div>
            </div>

            {/* Experience */}
            <div>
              <label className="block text-gray-300 mb-2">Tell us about your boosting experience *</label>
              <textarea
                value={formData.experience_description}
                onChange={e => setFormData({ ...formData, experience_description: e.target.value })}
                className="input w-full min-h-[120px]"
                placeholder="Describe your experience with WoW boosting, your achievements, highest keys completed, raid progress, PvP ratings, etc."
                required
              />
              <p className="text-gray-500 text-xs mt-1">Minimum 20 characters</p>
            </div>

            {/* Hours per week */}
            <div>
              <label className="block text-gray-300 mb-2">Hours available per week *</label>
              <input
                type="number"
                value={formData.hours_per_week}
                onChange={e => setFormData({ ...formData, hours_per_week: parseInt(e.target.value) || 0 })}
                className="input w-32"
                min="1"
                max="168"
                required
              />
              <p className="text-gray-500 text-xs mt-1">Approximate hours you can dedicate to boosting</p>
            </div>

            {/* Profile Links */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label className="block text-gray-300 mb-2">Raider.io Profile (optional)</label>
                <input
                  type="url"
                  value={formData.raiderio_url}
                  onChange={e => setFormData({ ...formData, raiderio_url: e.target.value })}
                  className="input w-full"
                  placeholder="https://raider.io/characters/..."
                />
              </div>
              <div>
                <label className="block text-gray-300 mb-2">Warcraftlogs Profile (optional)</label>
                <input
                  type="url"
                  value={formData.warcraftlogs_url}
                  onChange={e => setFormData({ ...formData, warcraftlogs_url: e.target.value })}
                  className="input w-full"
                  placeholder="https://www.warcraftlogs.com/character/..."
                />
              </div>
            </div>

            {/* Payment Preference */}
            <div>
              <label className="block text-gray-300 mb-2">Preferred Payment Method *</label>
              <select
                value={formData.payment_preference}
                onChange={e => setFormData({ ...formData, payment_preference: e.target.value as 'trade' | 'mail' | 'auction' })}
                className="input w-full sm:w-auto"
                required
              >
                {paymentOptions.map(opt => (
                  <option key={opt.value} value={opt.value}>{opt.label}</option>
                ))}
              </select>
              <p className="text-gray-500 text-xs mt-1">How you prefer to receive your gold earnings</p>
            </div>

            {/* Submit */}
            <div className="pt-4">
              <button
                type="submit"
                disabled={submitMutation.isPending}
                className="btn-primary w-full sm:w-auto px-8 py-3 text-lg disabled:opacity-50"
              >
                {submitMutation.isPending ? 'Submitting...' : 'Submit Application'}
              </button>
              {submitMutation.isError && (
                <p className="text-red-400 mt-2">
                  {(submitMutation.error as { response?: { data?: { detail?: string } } })?.response?.data?.detail || 'Failed to submit application. Please try again.'}
                </p>
              )}
            </div>
          </form>
        </div>
      </div>
    </div>
  )
}

export default JoinTeam
