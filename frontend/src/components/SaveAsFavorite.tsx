import { useState, type FormEvent } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Check, Star } from 'lucide-react'
import { toast } from 'sonner'
import { customerExperienceApi, CreateFavoriteData } from '../services/api'
import { apiReason } from '../utils/apiError'
import { characterIn } from '../utils/format'
import Field from './ui/Field'
import Modal from './ui/Modal'

interface SaveAsFavoriteProps {
  serviceId: string
  serviceName: string
  characterName: string
  characterRealm: string
  characterClass?: string
  faction: string
  region: string
  selectedOptions?: Record<string, unknown>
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
}: SaveAsFavoriteProps) {
  const queryClient = useQueryClient()
  const [isOpen, setIsOpen] = useState(false)
  const [name, setName] = useState('')

  const save = useMutation({
    mutationFn: (data: CreateFavoriteData) => customerExperienceApi.createFavorite(data),
    onSuccess: () => {
      setIsOpen(false)
      toast.success('Favorite saved')
      queryClient.invalidateQueries({ queryKey: ['favorites'] })
    },
  })

  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (!name.trim()) return

    save.mutate({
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

  const close = () => {
    setIsOpen(false)
    if (save.isError) save.reset()  // one that is on its way goes on, and is not sent twice
  }

  if (save.isSuccess) {
    return <span className="inline-flex items-center gap-1.5 text-sm text-green-400"><Check size={16} aria-hidden="true" /> In Your Favorites</span>
  }

  return (
    <>
      <button type="button" onClick={() => setIsOpen(true)} className="inline-flex items-center gap-1.5 min-h-[44px] -my-2 text-sm text-wow-gold hover:text-yellow-300 transition-colors">
        <Star size={16} fill="currentColor" aria-hidden="true" /> Save as Favorite
      </button>

      <Modal isOpen={isOpen} onClose={close} title="Save as Favorite">
        <form onSubmit={submit} className="space-y-4">
          <p className="text-sm text-gray-400">It is in My Orders, to order it again.</p>
          <div className="bg-midnight-deep rounded-lg p-3 text-sm break-words">
            {serviceName}
            <span className="block text-gray-400">{characterIn({ name: characterName, realm: characterRealm, region, faction })}</span>
          </div>
          <Field label="Name" required>
            {(control) => (
              <input {...control} type="text" value={name} onChange={(e) => setName(e.target.value)} placeholder={`${serviceName} - ${characterName}`} maxLength={100} className="input" />
            )}
          </Field>
          {/* A limit, or an option that the service asks for since then: trying again does not help, so they read the reason */}
          {save.isError && <p role="alert" className="text-red-400 text-sm">{apiReason(save.error, 'Failed to save. Please try again.')}</p>}
          <div className="flex gap-3">
            <button type="button" onClick={close} className="btn-secondary flex-1">Cancel</button>
            <button type="submit" disabled={!name.trim() || save.isPending} className="btn-primary flex-1">{save.isPending ? 'Saving...' : 'Save'}</button>
          </div>
        </form>
      </Modal>
    </>
  )
}
