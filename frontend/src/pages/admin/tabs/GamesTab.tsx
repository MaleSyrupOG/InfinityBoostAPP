import PageTitle from '../../../components/PageTitle'
import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useAuth } from '../../../context/AuthContext'
import { hasRole } from '../../../services/api/auth'
import { gamesApi, Game, CreateGameData, API_URL } from '../../../services/api'
import { SlidePanel, ConfirmAction, useToast } from '../../../components/admin/shared'
import DeletePictureDialog, { type PictureToDelete } from '../../../components/admin/DeletePictureDialog'
import { FailedQuery } from '../../../components/ui/QueryError'
import { apiReason } from '../../../utils/apiError'
import { counted } from '../../../utils/format'

function CardGridSkeleton({ count }: { count: number }) {
  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
      {[...Array(count)].map((_, i) => (
        <div key={i} className="bg-wow-accent rounded-lg p-4 animate-pulse">
          <div className="w-full h-40 bg-wow-accent/50 rounded mb-3" />
          <div className="h-5 w-40 bg-wow-accent/50 rounded mb-2" />
          <div className="h-4 w-24 bg-wow-accent/30 rounded mb-1" />
          <div className="h-3 w-32 bg-wow-accent/20 rounded" />
        </div>
      ))}
    </div>
  )
}

function slugify(text: string): string {
  return text
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/(^-|-$)/g, '')
}

export default function GamesTab() {
  const { user, isAuthenticated } = useAuth()
  const queryClient = useQueryClient()
  const { addToast } = useToast()
  const [editingGame, setEditingGame] = useState<Game | null>(null)
  const [isCreating, setIsCreating] = useState(false)
  const [deleteTarget, setDeleteTarget] = useState<Game | null>(null)
  const [picture, setPicture] = useState<PictureToDelete | null>(null)

  const gamesQuery = useQuery({
    queryKey: ['admin-games'],
    queryFn: () => gamesApi.listAll(),
    enabled: isAuthenticated && hasRole(user, 'admin'),
    staleTime: 30_000,
  })
  const { data: gamesData, isLoading } = gamesQuery

  const createMutation = useMutation({
    mutationFn: (data: CreateGameData) => gamesApi.create(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-games'] })
      queryClient.invalidateQueries({ queryKey: ['games'] })
      setIsCreating(false)
      addToast({ type: 'success', title: 'Game created' })
    },
    onError: (error: unknown) => {
      addToast({ type: 'error', title: 'Failed to create game', message: apiReason(error, 'Unknown error') })
    },
  })

  const updateMutation = useMutation({
    mutationFn: ({ id, data }: { id: string; data: Partial<CreateGameData> }) =>
      gamesApi.update(id, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-games'] })
      queryClient.invalidateQueries({ queryKey: ['games'] })
      setEditingGame(null)
      addToast({ type: 'success', title: 'Game updated' })
    },
    onError: (error: unknown) => {
      addToast({ type: 'error', title: 'Failed to update game', message: apiReason(error, 'Unknown error') })
    },
  })

  const deleteMutation = useMutation({
    mutationFn: (id: string) => gamesApi.delete(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-games'] })
      queryClient.invalidateQueries({ queryKey: ['games'] })
      setDeleteTarget(null)
      addToast({ type: 'success', title: 'Game deleted' })
    },
    onError: (error: unknown) => {
      addToast({ type: 'error', title: 'Failed to delete game', message: apiReason(error, 'Unknown error') })
    },
  })

  const uploadImageMutation = useMutation({
    mutationFn: ({ id, file }: { id: string; file: File }) =>
      gamesApi.uploadImage(id, file),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-games'] })
      addToast({ type: 'success', title: 'Image uploaded' })
    },
    onError: (err: any) => {
      addToast({ type: 'error', title: 'Failed to upload image', message: apiReason(err, err.message) })
    },
  })

  const deleteImageMutation = useMutation({
    mutationFn: (id: string) => gamesApi.deleteImage(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-games'] })
      addToast({ type: 'success', title: 'Image deleted' })
    },
  })

  const games: Game[] = gamesData?.data || []
  const isFormOpen = isCreating || !!editingGame

  const resolveImageUrl = (url: string | null) => {
    if (!url) return null
    if (url.startsWith('http')) return url
    return `${API_URL}${url}`
  }

  return (
    <>
      <div className="card p-4 sm:p-6">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
          <div>
            <PageTitle />
            <p className="text-sm text-gray-400 mt-1">
              Manage games that services are grouped under. Each service belongs to one game.
            </p>
          </div>
          <button
            onClick={() => setIsCreating(true)}
            className="btn-primary"
          >
            + Add Game
          </button>
        </div>

        {isLoading ? (
          <CardGridSkeleton count={3} />
        ) : gamesQuery.isLoadingError ? (
          <FailedQuery query={gamesQuery} what="the games" />
        ) : games.length === 0 ? (
          <div className="text-center py-12 text-gray-400">
            No games yet. Add your first game to start organizing services.
          </div>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
            {games.map((game) => (
              <div
                key={game.id}
                className="bg-wow-accent rounded-lg overflow-hidden"
              >
                {/* Game Image */}
                <div className="relative">
                  {game.image_url ? (
                    <div className="relative">
                      <img
                        src={resolveImageUrl(game.image_url)!}
                        alt={game.name}
                        className="w-full h-40 object-cover"
                      />
                      <button
                        onClick={() => setPicture({ of: game.name, onDelete: () => deleteImageMutation.mutate(game.id) })}
                        aria-label={`Delete the picture of ${game.name}`}
                        className="absolute top-2 right-2 bg-red-600 hover:bg-red-700 text-white p-1 rounded text-xs"
                      >
                        X
                      </button>
                    </div>
                  ) : (
                    <label className="flex items-center justify-center w-full h-40 border-2 border-dashed border-gray-600 cursor-pointer hover:border-wow-gold transition-colors bg-wow-card/30">
                      <div className="text-center text-gray-400">
                        <div className="text-2xl mb-1">+</div>
                        <div className="text-xs">Upload Image</div>
                      </div>
                      <input
                        type="file"
                        accept="image/*"
                        className="hidden"
                        onChange={(e) => {
                          const file = e.target.files?.[0]
                          if (file) uploadImageMutation.mutate({ id: game.id, file })
                        }}
                      />
                    </label>
                  )}
                </div>

                {/* Game Info */}
                <div className="p-4">
                  <div className="flex items-start justify-between mb-1">
                    <div className="flex-1">
                      <h3 className="font-bold text-white">{game.name}</h3>
                      {game.subtitle && (
                        <p className="text-wow-gold text-sm font-medium">{game.subtitle}</p>
                      )}
                    </div>
                    <div className="flex flex-col gap-1 items-end">
                      <span className={`text-xs px-2 py-1 rounded ${game.is_active ? 'bg-green-500/20 text-green-400' : 'bg-red-500/20 text-red-400'}`}>
                        {game.is_active ? 'Active' : 'Inactive'}
                      </span>
                    </div>
                  </div>

                  {game.description && (
                    <p className="text-xs text-gray-400 line-clamp-2 mb-2">{game.description}</p>
                  )}

                  <div className="flex items-center gap-3 text-xs text-gray-500 mb-3">
                    <span>Slug: <code className="text-gray-300">{game.slug}</code></span>
                    <span>Order: {game.sort_order}</span>
                    <span>{counted(game.service_count, 'service')}</span>
                  </div>

                  {/* Actions */}
                  <div className="flex gap-2">
                    <button
                      onClick={() => setEditingGame(game)}
                      className="flex-1 text-xs bg-blue-600 hover:bg-blue-700 px-2 py-1.5 rounded"
                    >
                      Edit
                    </button>
                    <button
                      onClick={() => updateMutation.mutate({
                        id: game.id,
                        data: { is_active: !game.is_active }
                      })}
                      className="flex-1 text-xs bg-yellow-600 hover:bg-yellow-700 px-2 py-1.5 rounded"
                    >
                      {game.is_active ? 'Disable' : 'Enable'}
                    </button>
                    <button
                      onClick={() => setDeleteTarget(game)}
                      className="text-xs bg-red-600 hover:bg-red-700 px-2 py-1.5 rounded"
                    >
                      Delete
                    </button>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Create/Edit Game SlidePanel */}
      <SlidePanel
        isOpen={isFormOpen}
        onClose={() => { setIsCreating(false); setEditingGame(null) }}
        title={editingGame ? 'Edit Game' : 'Create New Game'}
        width="lg"
      >
        <form
          onSubmit={(e) => {
            e.preventDefault()
            const form = e.target as HTMLFormElement
            const formData = new FormData(form)
            const gameData = {
              name: formData.get('name') as string,
              slug: formData.get('slug') as string,
              subtitle: (formData.get('subtitle') as string) || null,
              description: (formData.get('description') as string) || null,
              is_active: (formData.get('is_active') as string) === 'true',
              sort_order: parseInt(formData.get('sort_order') as string) || 0,
            }
            if (editingGame) {
              updateMutation.mutate({ id: editingGame.id, data: gameData })
            } else {
              createMutation.mutate({ ...gameData, image_url: null } as CreateGameData)
            }
          }}
          className="space-y-4"
        >
          <div>
            <label className="block text-sm mb-1">Name</label>
            <input
              type="text"
              name="name"
              className="input"
              defaultValue={editingGame?.name}
              placeholder="e.g., World of Warcraft"
              required
              onChange={(e) => {
                if (!editingGame) {
                  const slugField = e.target.form?.querySelector<HTMLInputElement>('[name=slug]')
                  if (slugField) {
                    const subtitleField = e.target.form?.querySelector<HTMLInputElement>('[name=subtitle]')
                    const subtitle = subtitleField?.value || ''
                    slugField.value = slugify(subtitle ? `${e.target.value}-${subtitle}` : e.target.value)
                  }
                }
              }}
            />
          </div>
          <div>
            <label className="block text-sm mb-1">Subtitle (expansion/version)</label>
            <input
              type="text"
              name="subtitle"
              className="input"
              defaultValue={editingGame?.subtitle || ''}
              placeholder="e.g., Midnight"
              onChange={(e) => {
                if (!editingGame) {
                  const slugField = e.target.form?.querySelector<HTMLInputElement>('[name=slug]')
                  const nameField = e.target.form?.querySelector<HTMLInputElement>('[name=name]')
                  if (slugField && nameField) {
                    slugField.value = slugify(e.target.value ? `${nameField.value}-${e.target.value}` : nameField.value)
                  }
                }
              }}
            />
          </div>
          <div>
            <label className="block text-sm mb-1">Slug</label>
            <input
              type="text"
              name="slug"
              className="input font-mono text-sm"
              defaultValue={editingGame?.slug}
              placeholder="e.g., wow-midnight"
              required
            />
            <p className="text-xs text-gray-500 mt-1">URL-friendly identifier. Must be unique.</p>
          </div>
          <div>
            <label className="block text-sm mb-1">Description</label>
            <textarea
              name="description"
              className="input"
              rows={3}
              defaultValue={editingGame?.description || ''}
              placeholder="Short description for the game card"
            />
          </div>
          {editingGame && (
            <div>
              <label className="block text-sm mb-1">Image</label>
              {editingGame.image_url ? (
                <div className="relative inline-block">
                  <img
                    src={resolveImageUrl(editingGame.image_url)!}
                    alt={editingGame.name}
                    className="w-full h-40 object-cover rounded"
                  />
                  <button
                    type="button"
                    onClick={() => setPicture({
                      of: editingGame.name,
                      onDelete: () => {
                        deleteImageMutation.mutate(editingGame.id)
                        setEditingGame({ ...editingGame, image_url: null })
                      },
                    })}
                    className="absolute top-2 right-2 bg-red-600 hover:bg-red-700 text-white px-2 py-1 rounded text-xs"
                  >
                    Remove
                  </button>
                </div>
              ) : (
                <label className="flex items-center justify-center w-full h-32 border-2 border-dashed border-gray-600 cursor-pointer hover:border-wow-gold transition-colors rounded bg-wow-card/30">
                  <div className="text-center text-gray-400">
                    <div className="text-2xl mb-1">+</div>
                    <div className="text-xs">{uploadImageMutation.isPending ? 'Uploading...' : 'Upload Image'}</div>
                  </div>
                  <input
                    type="file"
                    accept="image/*"
                    className="hidden"
                    onChange={(e) => {
                      const file = e.target.files?.[0]
                      if (file) {
                        uploadImageMutation.mutate({ id: editingGame.id, file }, {
                          onSuccess: (res: any) => {
                            setEditingGame({ ...editingGame, image_url: res.data.image_url })
                          }
                        })
                      }
                    }}
                  />
                </label>
              )}
              <p className="text-xs text-gray-500 mt-1">Max 5 MB. JPEG, PNG, GIF, WebP.</p>
            </div>
          )}
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-sm mb-1">Status</label>
              <select
                name="is_active"
                className="select"
                defaultValue={editingGame ? (editingGame.is_active ? 'true' : 'false') : 'true'}
              >
                <option value="true">Active</option>
                <option value="false">Inactive</option>
              </select>
            </div>
            <div>
              <label className="block text-sm mb-1">Sort Order</label>
              <input
                type="number"
                name="sort_order"
                className="input"
                defaultValue={editingGame?.sort_order ?? 0}
              />
            </div>
          </div>
          <div className="flex space-x-3 pt-2">
            <button
              type="button"
              onClick={() => { setIsCreating(false); setEditingGame(null) }}
              className="btn-secondary flex-1"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="btn-primary flex-1"
              disabled={createMutation.isPending || updateMutation.isPending}
            >
              {editingGame
                ? (updateMutation.isPending ? 'Saving...' : 'Save Changes')
                : (createMutation.isPending ? 'Creating...' : 'Create Game')
              }
            </button>
          </div>
        </form>
      </SlidePanel>

      <DeletePictureDialog picture={picture} onClose={() => setPicture(null)} />

      {/* A game with services is only disabled, as a service that was sold */}
      {deleteTarget && deleteTarget.service_count > 0 ? (
        <ConfirmAction
          isOpen
          onCancel={() => setDeleteTarget(null)}
          onConfirm={() => {
            updateMutation.mutate({ id: deleteTarget.id, data: { is_active: false } })
            setDeleteTarget(null)
          }}
          title="This Game Cannot Be Deleted"
          message={`${deleteTarget.name} has ${counted(deleteTarget.service_count, 'service')}. Move ${deleteTarget.service_count === 1 ? 'it to another game or delete it' : 'them to another game or delete them'} first.${deleteTarget.is_active ? ' Or disable it: it leaves the list of games, and its services stay as they are.' : ' It is disabled already.'}`}
          confirmLabel="Disable"
          cancelLabel={deleteTarget.is_active ? 'Cancel' : 'Close'}
          isNotice={!deleteTarget.is_active}
          variant="warning"
        />
      ) : (
        <ConfirmAction
          isOpen={!!deleteTarget}
          onCancel={() => setDeleteTarget(null)}
          onConfirm={() => {
            if (deleteTarget) deleteMutation.mutate(deleteTarget.id)
          }}
          title="Delete Game"
          message={`This deletes ${deleteTarget?.name} for good.`}
          confirmLabel="Delete"
          variant="danger"
          requireConfirmText="DELETE"
          isPending={deleteMutation.isPending}
        />
      )}
    </>
  )
}
