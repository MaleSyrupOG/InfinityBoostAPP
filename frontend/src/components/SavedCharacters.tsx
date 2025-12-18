import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { customerApi, SavedCharacter, CreateCharacterData } from '../services/api'

const factionColors = {
  alliance: 'bg-blue-600',
  horde: 'bg-red-600',
}

function SavedCharacters() {
  const queryClient = useQueryClient()
  const [showForm, setShowForm] = useState(false)
  const [formData, setFormData] = useState<CreateCharacterData>({
    name: '',
    realm: '',
    region: 'eu',
    faction: 'horde',
    character_class: '',
    is_default: false,
  })

  const { data: characters, isLoading } = useQuery({
    queryKey: ['saved-characters'],
    queryFn: async () => {
      const res = await customerApi.getCharacters()
      return res.data as SavedCharacter[]
    },
  })

  const createMutation = useMutation({
    mutationFn: (data: CreateCharacterData) => customerApi.createCharacter(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['saved-characters'] })
      setShowForm(false)
      setFormData({
        name: '',
        realm: '',
        region: 'eu',
        faction: 'horde',
        character_class: '',
        is_default: false,
      })
    },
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

  return (
    <div className="card">
      <div className="flex items-center justify-between mb-4">
        <h2 className="text-xl font-bold">Saved Characters</h2>
        <button
          onClick={() => setShowForm(!showForm)}
          className="text-sm text-wow-gold hover:underline"
        >
          {showForm ? 'Cancel' : '+ Add Character'}
        </button>
      </div>

      {showForm && (
        <form onSubmit={handleSubmit} className="mb-6 p-4 bg-gray-800 rounded-lg">
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label className="block text-sm text-gray-400 mb-1">Character Name</label>
              <input
                type="text"
                className="input"
                value={formData.name}
                onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                required
              />
            </div>
            <div>
              <label className="block text-sm text-gray-400 mb-1">Realm</label>
              <input
                type="text"
                className="input"
                value={formData.realm}
                onChange={(e) => setFormData({ ...formData, realm: e.target.value })}
                required
              />
            </div>
            <div>
              <label className="block text-sm text-gray-400 mb-1">Region</label>
              <select
                className="input"
                value={formData.region}
                onChange={(e) => setFormData({ ...formData, region: e.target.value })}
              >
                <option value="eu">EU</option>
                <option value="us">US</option>
                <option value="kr">KR</option>
                <option value="tw">TW</option>
              </select>
            </div>
            <div>
              <label className="block text-sm text-gray-400 mb-1">Faction</label>
              <select
                className="input"
                value={formData.faction}
                onChange={(e) => setFormData({ ...formData, faction: e.target.value })}
              >
                <option value="horde">Horde</option>
                <option value="alliance">Alliance</option>
              </select>
            </div>
            <div>
              <label className="block text-sm text-gray-400 mb-1">Class (Optional)</label>
              <input
                type="text"
                className="input"
                value={formData.character_class || ''}
                onChange={(e) => setFormData({ ...formData, character_class: e.target.value })}
                placeholder="e.g., Warrior, Mage"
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
          <button
            type="submit"
            disabled={createMutation.isPending}
            className="btn-primary mt-4"
          >
            {createMutation.isPending ? 'Saving...' : 'Save Character'}
          </button>
        </form>
      )}

      {isLoading ? (
        <div className="text-gray-400">Loading...</div>
      ) : !characters?.length ? (
        <p className="text-gray-400 text-sm">
          No saved characters yet. Add one for faster ordering!
        </p>
      ) : (
        <div className="space-y-3">
          {characters.map((char) => (
            <div
              key={char.id}
              className="flex items-center justify-between p-3 bg-gray-800 rounded-lg"
            >
              <div className="flex items-center space-x-3">
                <div
                  className={`w-2 h-8 rounded ${
                    factionColors[char.faction as keyof typeof factionColors] || 'bg-gray-600'
                  }`}
                />
                <div>
                  <div className="font-medium flex items-center space-x-2">
                    <span>{char.name}</span>
                    {char.is_default && (
                      <span className="text-xs bg-wow-gold/20 text-wow-gold px-2 py-0.5 rounded">
                        Default
                      </span>
                    )}
                  </div>
                  <div className="text-sm text-gray-400">
                    {char.realm} ({char.region.toUpperCase()})
                    {char.character_class && ` - ${char.character_class}`}
                  </div>
                </div>
              </div>
              <button
                onClick={() => deleteMutation.mutate(char.id)}
                disabled={deleteMutation.isPending}
                className="text-red-400 hover:text-red-300 text-sm"
              >
                Delete
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

export default SavedCharacters
