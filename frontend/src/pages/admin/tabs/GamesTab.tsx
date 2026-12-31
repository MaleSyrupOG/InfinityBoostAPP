import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useAuth } from '../../../context/AuthContext'
import { hasRole } from '../../../services/api/auth'
import { gamesApi, Game, CreateGameData } from '../../../services/api'
import EmptyState from '../../../components/EmptyState'
import PageHead, { CreateButton } from '../../../components/admin/PageHead'
import RemoveImageDialog, { type ImageToRemove } from '../../../components/admin/RemoveImageDialog'
import { SlidePanel, ConfirmAction, useToast } from '../../../components/admin/shared'
import Field from '../../../components/ui/Field'
import { FailedQuery } from '../../../components/ui/QueryError'
import StatusBadge from '../../../components/ui/StatusBadge'
import { apiReason } from '../../../utils/apiError'
import { counted } from '../../../utils/format'
import CardGridSkeleton, { CARD_GRID } from './CardGridSkeleton'
import CatalogButtons, { ON_OR_OFF, whatWasDone } from './CatalogButtons'
import CatalogImage, { ImageField } from './CatalogImage'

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
  const [image, setImage] = useState<ImageToRemove | null>(null)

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
      addToast({ type: 'error', title: 'Failed to create the game', message: apiReason(error, 'Try again.') })
    },
  })

  const updateMutation = useMutation({
    mutationFn: ({ id, data }: { id: string; data: Partial<CreateGameData> }) =>
      gamesApi.update(id, data),
    onSuccess: (_answer, { data }) => {
      queryClient.invalidateQueries({ queryKey: ['admin-games'] })
      queryClient.invalidateQueries({ queryKey: ['games'] })
      setEditingGame(null)
      addToast({ type: 'success', title: whatWasDone('Game', data) })
    },
    onError: (error: unknown) => {
      addToast({ type: 'error', title: 'Failed to update the game', message: apiReason(error, 'Try again.') })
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
      addToast({ type: 'error', title: 'Failed to delete the game', message: apiReason(error, 'Try again.') })
    },
  })

  const uploadImageMutation = useMutation({
    mutationFn: ({ id, file }: { id: string; file: File }) =>
      gamesApi.uploadImage(id, file),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-games'] })
      addToast({ type: 'success', title: 'Image uploaded' })
    },
    onError: (error: unknown) => {
      addToast({ type: 'error', title: 'Failed to upload the image', message: apiReason(error, 'Try again.') })
    },
  })

  const deleteImageMutation = useMutation({
    mutationFn: (id: string) => gamesApi.deleteImage(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-games'] })
      addToast({ type: 'success', title: 'Image removed' })
    },
    onError: (error: unknown) => {
      addToast({ type: 'error', title: 'Failed to remove the image', message: apiReason(error, 'Try again.') })
    },
  })

  const games: Game[] = gamesData?.data || []
  const isFormOpen = isCreating || !!editingGame

  /** The image as it is now, which is not saved with the form. */
  const imageOf = (game: Game, isInForm = false) => (
    <CatalogImage
      name={game.name} url={(games.find(({ id }) => id === game.id) ?? game).image_url} isInForm={isInForm}
      isUploading={uploadImageMutation.isPending && uploadImageMutation.variables.id === game.id}
      onUpload={(file) => uploadImageMutation.mutate({ id: game.id, file })}
      onRemove={() => setImage({ of: game.name, onRemove: () => deleteImageMutation.mutate(game.id) })}
    />
  )
  const closeForm = () => {
    setIsCreating(false)
    setEditingGame(null)
  }

  return (
    <div className="space-y-4 sm:space-y-6">
      <PageHead
        about="Each service belongs to a game, and the website shows it there."
        main={<CreateButton onClick={() => setIsCreating(true)}>Create Game</CreateButton>}
      />

      <div className="card p-4 sm:p-6">
        {isLoading ? (
          <CardGridSkeleton count={3} />
        ) : gamesQuery.isLoadingError ? (
          <FailedQuery query={gamesQuery} what="the games" />
        ) : games.length === 0 ? (
          <EmptyState variant="generic" title="No Games Yet" description="Create the first game, then add its services." />
        ) : (
          <div className={CARD_GRID}>
            {games.map((game) => (
              <article key={game.id} aria-label={game.name} className="bg-wow-accent rounded-lg p-4 flex flex-col min-w-0">
                {imageOf(game)}

                <div className="flex items-start justify-between gap-3 mt-3 mb-1">
                  <div className="flex-1 min-w-0 break-words">
                    <h3 className="font-bold text-white">{game.name}</h3>
                    {game.subtitle && <p className="text-wow-gold text-sm font-medium">{game.subtitle}</p>}
                  </div>
                  <StatusBadge kind="on_off" status={game.is_active ? 'on' : 'off'} />
                </div>
                {game.description && <p className="text-xs text-gray-400 line-clamp-2 mb-2">{game.description}</p>}
                <p className="text-xs text-gray-400">{counted(game.service_count, 'service')}</p>

                <CatalogButtons
                  isOn={game.is_active} onEdit={() => setEditingGame(game)} onDelete={() => setDeleteTarget(game)}
                  onTurn={(is_active) => updateMutation.mutate({ id: game.id, data: { is_active } })}
                />
              </article>
            ))}
          </div>
        )}
      </div>

      <SlidePanel isOpen={isFormOpen} onClose={closeForm} title={editingGame ? 'Edit Game' : 'Create Game'} width="lg">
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
          <Field label="Name" required>
            {(control) => (
              <input
                {...control}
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
            )}
          </Field>
          <Field label="Subtitle" optional hint="Its expansion or its version.">
            {(control) => (
              <input
                {...control}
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
            )}
          </Field>
          <Field label="Slug" required hint="Its name in the addresses of the website: small letters, numbers and hyphens. No other game can have it.">
            {(control) => <input {...control} type="text" name="slug" className="input font-mono text-sm" defaultValue={editingGame?.slug} placeholder="e.g., wow-midnight" required />}
          </Field>
          <Field label="Description" optional>
            {(control) => <textarea {...control} name="description" className="input" rows={3} defaultValue={editingGame?.description || ''} placeholder="Short description for the card of the game" />}
          </Field>
          <ImageField>{editingGame && imageOf(editingGame, true)}</ImageField>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Status" required>
              {(control) => (
                <select {...control} name="is_active" className="select" defaultValue={String(editingGame?.is_active ?? true)}>
                  {ON_OR_OFF.map(([value, name]) => <option key={value} value={value}>{name}</option>)}
                </select>
              )}
            </Field>
            <Field label="Sort Order" optional hint="The lowest goes first.">
              {(control) => <input {...control} type="number" name="sort_order" className="input" defaultValue={editingGame?.sort_order ?? 0} />}
            </Field>
          </div>
          <div className="flex gap-3 pt-2">
            <button type="button" onClick={closeForm} className="btn-secondary flex-1">Cancel</button>
            <button type="submit" className="btn-primary flex-1" disabled={createMutation.isPending || updateMutation.isPending}>
              {editingGame
                ? (updateMutation.isPending ? 'Saving...' : 'Save Changes')
                : (createMutation.isPending ? 'Creating...' : 'Create Game')
              }
            </button>
          </div>
        </form>
      </SlidePanel>

      <RemoveImageDialog image={image} onClose={() => setImage(null)} />

      {/* A game with services is only turned off, as a service that was sold */}
      {deleteTarget && deleteTarget.service_count > 0 ? (
        <ConfirmAction
          isOpen
          onCancel={() => setDeleteTarget(null)}
          onConfirm={() => {
            updateMutation.mutate({ id: deleteTarget.id, data: { is_active: false } })
            setDeleteTarget(null)
          }}
          title="This Game Cannot Be Deleted"
          message={`${deleteTarget.name} has ${counted(deleteTarget.service_count, 'service')}. Move ${deleteTarget.service_count === 1 ? 'it to another game or delete it' : 'them to another game or delete them'} first.${deleteTarget.is_active ? ' Or turn it off: it leaves the list of games, and its services stay as they are.' : ' It is off already.'}`}
          confirmLabel="Turn Off"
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
    </div>
  )
}
