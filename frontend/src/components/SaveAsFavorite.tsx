import { useEffect, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { customerExperienceApi, CreateFavoriteData } from '../services/api'
import { apiReason } from '../utils/apiError'

interface SaveAsFavoriteProps {
  serviceId: string
  serviceName: string
  characterName: string
  characterRealm: string
  characterClass?: string
  faction: string
  region: string
  selectedOptions?: Record<string, unknown>
  /** Its window opens or closes. A function that does not change, as the one of a state. */
  onOpen?: (isOpen: boolean) => void
}

export default function SaveAsFavorite({
  serviceId,
  serviceName,
  characterName,
  characterRealm,
  characterClass,
  faction,
  region,
  selectedOptions,
  onOpen,
}: SaveAsFavoriteProps) {
  const queryClient = useQueryClient()
  const [showModal, setShowModal] = useState(false)
  const [name, setName] = useState('')
  const [saved, setSaved] = useState(false)
  useEffect(() => {
    onOpen?.(showModal)
    return () => onOpen?.(false)
  }, [showModal, onOpen])

  const saveMutation = useMutation({
    mutationFn: (data: CreateFavoriteData) => customerExperienceApi.createFavorite(data),
    onSuccess: () => {
      setSaved(true)
      setShowModal(false)
      queryClient.invalidateQueries({ queryKey: ['favorites'] })
    },
  })

  const handleSave = () => {
    if (!name.trim()) return

    saveMutation.mutate({
      name: name.trim(),
      service_id: serviceId,
      character_name: characterName,
      character_realm: characterRealm,
      character_class: characterClass,
      faction,
      region,
      selected_options: selectedOptions,
    })
  }

  // A limit, or an option that the service asks for since then: trying again does not help, so they read the reason.
  const reason = apiReason(saveMutation.error, 'Failed to save. Please try again.')

  if (saved) {
    return (
      <button disabled className="text-green-400 text-sm flex items-center gap-1">
        <span>✓</span> Saved to Favorites
      </button>
    )
  }

  return (
    <>
      <button
        onClick={() => setShowModal(true)}
        className="text-wow-gold hover:text-yellow-300 text-sm flex items-center gap-1 transition-colors"
      >
        <span>⭐</span> Save as Favorite
      </button>

      {showModal && (
        <div
          className="fixed inset-0 bg-black/70 z-50 flex items-center justify-center p-4"
          onClick={() => setShowModal(false)}
        >
          <div
            className="bg-wow-card rounded-lg p-6 max-w-md w-full"
            onClick={(e) => e.stopPropagation()}
          >
            <h3 className="text-lg font-bold mb-4">Save as Favorite</h3>
            <p className="text-sm text-gray-400 mb-4">
              Save this order configuration for quick reordering later.
            </p>

            <div className="mb-4">
              <label className="block text-sm text-gray-400 mb-1">Template Name</label>
              <input
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder={`${serviceName} - ${characterName}`}
                maxLength={100}
                className="input w-full"
                autoFocus
              />
            </div>

            <div className="bg-midnight-void/50 rounded p-3 mb-4 text-sm">
              <div className="text-gray-400">Will save:</div>
              <div className="mt-1">{serviceName}</div>
              <div className="text-gray-400">
                {characterName} @ {characterRealm} ({region.toUpperCase()})
              </div>
            </div>

            <div className="flex gap-3">
              <button
                onClick={() => setShowModal(false)}
                className="btn-secondary flex-1"
              >
                Cancel
              </button>
              <button
                onClick={handleSave}
                disabled={!name.trim() || saveMutation.isPending}
                className="btn-primary flex-1"
              >
                {saveMutation.isPending ? 'Saving...' : 'Save'}
              </button>
            </div>

            {saveMutation.isError && (
              <div className="text-red-400 text-sm mt-3" role="alert">
                {reason}
              </div>
            )}
          </div>
        </div>
      )}
    </>
  )
}
