import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { customerApi, SavedCharacter, CreateCharacterData, UpdateCharacterData } from '../services/api'
import { nameOfKey } from '../utils/wow-constants'
import ClassSelect from './ClassSelect'
import { apiReason } from '../utils/apiError'
import { FailedQuery } from './ui/QueryError'

const factionColors = {
  alliance: 'bg-blue-600',
  horde: 'bg-red-600',
}

/** Nobody has said the region nor the faction yet, and an order that is made with it takes them. */
const NEW_CHARACTER: CreateCharacterData = { name: '', realm: '', region: '', faction: '', character_class: '', is_default: false }

interface EditFormData {
  name: string
  realm: string
  region: string
  faction: string
  character_class: string
  is_default: boolean
}

interface EditFormErrors {
  name?: string
  realm?: string
}

function SavedCharacters() {
  const queryClient = useQueryClient()
  const [showForm, setShowForm] = useState(false)
  const [editingId, setEditingId] = useState<string | null>(null)
  const [editFormData, setEditFormData] = useState<EditFormData>({
    name: '',
    realm: '',
    region: 'eu',
    faction: 'horde',
    character_class: '',
    is_default: false,
  })
  const [editErrors, setEditErrors] = useState<EditFormErrors>({})
  const [editApiError, setEditApiError] = useState<string | null>(null)
  const [formData, setFormData] = useState<CreateCharacterData>(NEW_CHARACTER)

  const charactersQuery = useQuery({
    queryKey: ['saved-characters'],
    queryFn: async () => {
      const res = await customerApi.getCharacters()
      return res.data as SavedCharacter[]
    },
  })

  const { data: characters } = charactersQuery

  const createMutation = useMutation({
    mutationFn: (data: CreateCharacterData) => customerApi.createCharacter(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['saved-characters'] })
      setShowForm(false)
      setFormData(NEW_CHARACTER)
    },
  })

  const updateMutation = useMutation({
    mutationFn: ({ id, data }: { id: string; data: UpdateCharacterData }) =>
      customerApi.updateCharacter(id, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['saved-characters'] })
      setEditingId(null)
      setEditErrors({})
      setEditApiError(null)
    },
    onError: (error) => setEditApiError(apiReason(error, 'Failed to update character. Please try again.')),
  })

  const deleteMutation = useMutation({
    mutationFn: (id: string) => customerApi.deleteCharacter(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['saved-characters'] })
    },
  })

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    createMutation.mutate(formData)
  }

  const startEdit = (char: SavedCharacter) => {
    setEditingId(char.id)
    setEditFormData({
      name: char.name,
      realm: char.realm,
      region: char.region,
      faction: char.faction,
      character_class: char.character_class || '',
      is_default: char.is_default,
    })
    setEditErrors({})
    setEditApiError(null)
  }

  const cancelEdit = () => {
    setEditingId(null)
    setEditErrors({})
    setEditApiError(null)
  }

  const validateEditForm = (): boolean => {
    const errors: EditFormErrors = {}
    if (!editFormData.name.trim()) {
      errors.name = 'Name is required'
    } else if (editFormData.name.trim().length < 2) {
      errors.name = 'Name must be at least 2 characters'
    } else if (editFormData.name.trim().length > 50) {
      errors.name = 'Name must be 50 characters or less'
    }
    if (!editFormData.realm.trim()) {
      errors.realm = 'Realm is required'
    } else if (editFormData.realm.trim().length < 2) {
      errors.realm = 'Realm must be at least 2 characters'
    } else if (editFormData.realm.trim().length > 50) {
      errors.realm = 'Realm must be 50 characters or less'
    }
    setEditErrors(errors)
    return Object.keys(errors).length === 0
  }

  const handleEditSave = (charId: string) => {
    if (!validateEditForm()) return

    const original = characters?.find(c => c.id === charId)
    if (!original) return

    const updateData: UpdateCharacterData = {}
    if (editFormData.name.trim() !== original.name) updateData.name = editFormData.name.trim()
    if (editFormData.realm.trim() !== original.realm) updateData.realm = editFormData.realm.trim()
    if (editFormData.region !== original.region) updateData.region = editFormData.region
    if (editFormData.faction !== original.faction) updateData.faction = editFormData.faction
    if ((editFormData.character_class || null) !== original.character_class) {
      updateData.character_class = editFormData.character_class || null
    }
    if (editFormData.is_default !== original.is_default) updateData.is_default = editFormData.is_default

    if (Object.keys(updateData).length === 0) {
      setEditingId(null)
      return
    }

    updateMutation.mutate({ id: charId, data: updateData })
  }

  return (
    <section aria-labelledby="saved-characters-title" className="bg-wow-card border border-midnight-purple/30 rounded-lg p-6">
      <div className="flex items-center justify-between mb-4">
        <h2 id="saved-characters-title" className="text-lg font-semibold text-white">Saved Characters</h2>
        <button
          onClick={() => { createMutation.reset(); setShowForm(!showForm) }}
          className="text-sm text-wow-gold hover:underline"
        >
          {showForm ? 'Cancel' : '+ Add Character'}
        </button>
      </div>

      {showForm && (
        <form onSubmit={handleSubmit} className="mb-6 p-4 bg-gray-800 rounded-lg">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label htmlFor="new-character-name" className="block text-sm text-gray-400 mb-1">Character Name</label>
              <input
                id="new-character-name"
                type="text"
                className="input"
                value={formData.name}
                onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                required
                minLength={2}
                maxLength={50}
              />
            </div>
            <div>
              <label htmlFor="new-character-realm" className="block text-sm text-gray-400 mb-1">Realm</label>
              <input
                id="new-character-realm"
                type="text"
                className="input"
                value={formData.realm}
                onChange={(e) => setFormData({ ...formData, realm: e.target.value })}
                required
                minLength={2}
                maxLength={50}
              />
            </div>
            <div>
              <label htmlFor="new-character-region" className="block text-sm text-gray-400 mb-1">Region</label>
              <select
                id="new-character-region"
                className="input"
                value={formData.region}
                onChange={(e) => setFormData({ ...formData, region: e.target.value })}
                required
              >
                <option value="">Choose the region</option>
                <option value="eu">EU</option>
                <option value="us">US</option>
                <option value="kr">KR</option>
                <option value="tw">TW</option>
              </select>
            </div>
            <div>
              <label htmlFor="new-character-faction" className="block text-sm text-gray-400 mb-1">Faction</label>
              <select
                id="new-character-faction"
                className="input"
                value={formData.faction}
                onChange={(e) => setFormData({ ...formData, faction: e.target.value })}
                required
              >
                <option value="">Choose the faction</option>
                <option value="horde">Horde</option>
                <option value="alliance">Alliance</option>
              </select>
            </div>
            <div>
              <label className="block text-sm text-gray-400 mb-1">Class (Optional)</label>
              <ClassSelect
                className="input"
                aria-label="Class"
                value={formData.character_class || ''}
                onChange={(key) => setFormData({ ...formData, character_class: key })}
              />
            </div>
            <div className="flex items-end">
              <label className="flex items-center space-x-2">
                <input
                  type="checkbox"
                  checked={formData.is_default}
                  onChange={(e) => setFormData({ ...formData, is_default: e.target.checked })}
                  className="rounded"
                />
                <span className="text-sm">Set as default</span>
              </label>
            </div>
          </div>
          {createMutation.isError && (
            <div className="mt-4 bg-red-500/20 border border-red-500 rounded p-2 text-red-400 text-xs" role="alert">
              {apiReason(createMutation.error, 'Failed to save character. Please try again.')}
            </div>
          )}
          <button
            type="submit"
            disabled={createMutation.isPending}
            className="btn-primary mt-4"
          >
            {createMutation.isPending ? 'Saving...' : 'Save Character'}
          </button>
        </form>
      )}

      {charactersQuery.isLoading ? (
        <div className="text-gray-400">Loading...</div>
      ) : charactersQuery.isLoadingError ? (
        <FailedQuery query={charactersQuery} what="your characters" />
      ) : !characters?.length ? (
        <p className="text-gray-400 text-sm">
          No saved characters yet. Add one for faster ordering!
        </p>
      ) : (
        <div className="space-y-3">
          {characters.map((char) => (
            <div
              key={char.id}
              className="p-3 bg-gray-800 rounded-lg"
            >
              {editingId === char.id ? (
                <div className="space-y-3">
                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <label htmlFor={`edit-name-${char.id}`} className="block text-xs text-gray-400 mb-1">Name</label>
                      <input
                        id={`edit-name-${char.id}`}
                        type="text"
                        className={`input w-full min-h-[44px] text-sm ${editErrors.name ? 'border-red-500' : ''}`}
                        value={editFormData.name}
                        onChange={(e) => setEditFormData({ ...editFormData, name: e.target.value })}
                        aria-required="true"
                        aria-invalid={!!editErrors.name}
                        minLength={2}
                        maxLength={50}
                      />
                      {editErrors.name && (
                        <span className="text-red-400 text-xs" role="alert">{editErrors.name}</span>
                      )}
                    </div>
                    <div>
                      <label htmlFor={`edit-realm-${char.id}`} className="block text-xs text-gray-400 mb-1">Realm</label>
                      <input
                        id={`edit-realm-${char.id}`}
                        type="text"
                        className={`input w-full min-h-[44px] text-sm ${editErrors.realm ? 'border-red-500' : ''}`}
                        value={editFormData.realm}
                        onChange={(e) => setEditFormData({ ...editFormData, realm: e.target.value })}
                        aria-required="true"
                        aria-invalid={!!editErrors.realm}
                        minLength={2}
                        maxLength={50}
                      />
                      {editErrors.realm && (
                        <span className="text-red-400 text-xs" role="alert">{editErrors.realm}</span>
                      )}
                    </div>
                    <div>
                      <label htmlFor={`edit-region-${char.id}`} className="block text-xs text-gray-400 mb-1">Region</label>
                      <select
                        id={`edit-region-${char.id}`}
                        className="input w-full min-h-[44px] text-sm"
                        value={editFormData.region}
                        onChange={(e) => setEditFormData({ ...editFormData, region: e.target.value })}
                      >
                        <option value="eu">EU</option>
                        <option value="us">US</option>
                        <option value="kr">KR</option>
                        <option value="tw">TW</option>
                      </select>
                    </div>
                    <div>
                      <label htmlFor={`edit-faction-${char.id}`} className="block text-xs text-gray-400 mb-1">Faction</label>
                      <select
                        id={`edit-faction-${char.id}`}
                        className="input w-full min-h-[44px] text-sm"
                        value={editFormData.faction}
                        onChange={(e) => setEditFormData({ ...editFormData, faction: e.target.value })}
                      >
                        <option value="horde">Horde</option>
                        <option value="alliance">Alliance</option>
                      </select>
                    </div>
                    <div>
                      <label htmlFor={`edit-class-${char.id}`} className="block text-xs text-gray-400 mb-1">Class</label>
                      <ClassSelect
                        id={`edit-class-${char.id}`}
                        className="input w-full min-h-[44px] text-sm"
                        value={editFormData.character_class}
                        onChange={(key) => setEditFormData({ ...editFormData, character_class: key })}
                      />
                    </div>
                    <div className="flex items-end">
                      <label className="flex items-center space-x-2">
                        <input
                          type="checkbox"
                          checked={editFormData.is_default}
                          onChange={(e) => setEditFormData({ ...editFormData, is_default: e.target.checked })}
                          className="rounded"
                        />
                        <span className="text-xs">Default</span>
                      </label>
                    </div>
                  </div>
                  {editApiError && (
                    <div className="bg-red-500/20 border border-red-500 rounded p-2 text-red-400 text-xs" role="alert">
                      {editApiError}
                    </div>
                  )}
                  <div className="flex gap-2">
                    <button
                      onClick={() => handleEditSave(char.id)}
                      disabled={updateMutation.isPending}
                      className="btn-primary text-sm min-h-[44px] px-4"
                      aria-label={`Save changes to ${char.name}`}
                    >
                      {updateMutation.isPending ? 'Saving...' : 'Save'}
                    </button>
                    <button
                      onClick={cancelEdit}
                      className="btn-secondary text-sm min-h-[44px] px-4"
                      aria-label="Cancel editing"
                    >
                      Cancel
                    </button>
                  </div>
                </div>
              ) : (
                <div className="flex items-center justify-between gap-3">
                  <div className="flex items-center space-x-3 min-w-0">
                    <div
                      className={`w-2 h-8 shrink-0 rounded ${
                        factionColors[char.faction as keyof typeof factionColors] || 'bg-gray-600'
                      }`}
                    />
                    <div className="min-w-0">
                      <div className="font-medium flex flex-wrap items-center gap-x-2">
                        <span className="min-w-0 break-words">{char.name}</span>
                        {char.is_default && (
                          <span className="text-xs bg-wow-gold/20 text-wow-gold px-2 py-0.5 rounded">
                            Default
                          </span>
                        )}
                      </div>
                      <div className="text-sm text-gray-400 break-words">
                        {char.realm} ({char.region.toUpperCase()})
                        {char.character_class && ` - ${nameOfKey(char.character_class)}`}
                      </div>
                    </div>
                  </div>
                  <div className="flex items-center gap-3 shrink-0">
                    <button
                      onClick={() => startEdit(char)}
                      className="text-wow-gold hover:text-wow-gold/80 text-sm min-w-[44px] min-h-[44px] flex items-center justify-center"
                      aria-label={`Edit ${char.name}`}
                    >
                      Edit
                    </button>
                    <button
                      onClick={() => deleteMutation.mutate(char.id)}
                      disabled={deleteMutation.isPending}
                      className="text-red-400 hover:text-red-300 text-sm min-w-[44px] min-h-[44px] flex items-center justify-center"
                      aria-label={`Delete ${char.name}`}
                    >
                      Delete
                    </button>
                  </div>
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </section>
  )
}

export default SavedCharacters
