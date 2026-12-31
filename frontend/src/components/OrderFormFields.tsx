import type { Service, ServiceOption, ChoiceItem, SavedCharacter } from '../services/api'
import { useFriendCodesTaken } from '../hooks/useConfig'
import Choice, { FACTIONS, regionOptions, StillToChoose, type Faction } from './Choice'
import ClassSelect from './ClassSelect'
import type { Region } from '../types/region'
import { modifierLabel } from '../utils/price'

interface FormData {
  character_name: string
  character_realm: string
  character_class: string
  /** Both are empty until they are said. */
  region: Region | ''
  faction: Faction | ''
  notes: string
  referral_code: string
  selected_options: Record<string, unknown>
}

interface FormErrors {
  character_name?: string
  character_realm?: string
  region?: string
  faction?: string
  [key: string]: string | undefined
}

export function getSelectChoices(choices: ServiceOption['choices']): ChoiceItem[] {
  if (!choices) return []
  if (Array.isArray(choices)) return choices
  if ('items' in choices && Array.isArray(choices.items)) return choices.items
  return []
}

interface OrderFormFieldsProps {
  service: Service
  /** The one whose price is shown. */
  region: string
  /** Where the service is sold. */
  regions: Region[]
  formData: FormData
  errors: FormErrors
  onFieldChange: (field: string, value: string) => void
  onOptionChange: (optionName: string, value: unknown) => void
  onCharacterSelect: (characterId: string) => void
  selectedCharacterId: string | null
  selectedCharacterSnapshot: SavedCharacter | null
  savedCharacters: SavedCharacter[]
  isAuthenticated: boolean
  formatGold: (amount: number) => string
  submitLabel: string
  canSubmit: boolean
  /** Required choices that the customer has not made yet. */
  missingOptions: string[]
  /** Whoever has ordered before is not asked for a code: no new one is taken. */
  asksForCode: boolean
  /** Why the code cannot be used, and what it gives if it can. Null until the API says it. */
  codeProblem: string | null
  codeGives: string | null
  apiError: string | null
  onSubmit: (e: React.FormEvent) => void
  onClose: () => void
  isSubmitting: boolean
  reorderData?: { from: string } | null
  /** The saved character that they changed here, and if the change is for its next orders too. Null: it is as it was. */
  characterUpdate: { name: string; isWanted: boolean; onChange: (isWanted: boolean) => void } | null
}

export default function OrderFormFields({
  service,
  region,
  regions,
  formData,
  errors,
  onFieldChange,
  onOptionChange,
  onCharacterSelect,
  selectedCharacterId,
  selectedCharacterSnapshot,
  savedCharacters,
  isAuthenticated,
  formatGold,
  submitLabel,
  canSubmit,
  missingOptions,
  asksForCode,
  codeProblem,
  codeGives,
  apiError,
  onSubmit,
  onClose,
  isSubmitting,
  reorderData,
  characterUpdate,
}: OrderFormFieldsProps) {
  const friendCodes = useFriendCodesTaken()

  return (
    <>
      <div className="flex items-center justify-between mb-4 sm:mb-6">
        <h2 id="order-modal-title" className="text-lg sm:text-xl font-bold">Place Order</h2>
        <button
          onClick={onClose}
          className="text-gray-400 hover:text-white p-2 min-w-[44px] min-h-[44px] flex items-center justify-center"
          aria-label="Close order form"
        >
          ✕
        </button>
      </div>

      {/* Reorder Info Banner */}
      {reorderData && (
        <div className="bg-blue-500/10 border border-blue-500/30 rounded-lg p-3 mb-4 text-sm text-blue-300 break-words" data-testid="reorder-banner">
          Reordering from {reorderData.from}. Prices reflect current rates.
        </div>
      )}

      <form onSubmit={onSubmit} className="space-y-4" noValidate>
        {/* Saved Character Selector */}
        {isAuthenticated && savedCharacters.length > 0 && (
          <div>
            <label htmlFor="order-saved-character" className="block text-sm font-medium mb-1">
              Saved Character
            </label>
            <select
              id="order-saved-character"
              aria-label="Select saved character"
              className="input w-full min-h-[44px]"
              value={selectedCharacterId || ''}
              onChange={(e) => onCharacterSelect(e.target.value)}
            >
              <option value="">New Character</option>
              {savedCharacters.map((char) => (
                <option key={char.id} value={char.id}>
                  {char.name} - {char.realm} ({char.region.toUpperCase()})
                  {char.is_default ? ' ★' : ''}
                </option>
              ))}
            </select>
            {selectedCharacterId && selectedCharacterSnapshot &&
              selectedCharacterSnapshot.region !== region && (
                <p className="text-xs text-yellow-400 mt-1">
                  Note: This character is on {selectedCharacterSnapshot.region.toUpperCase()} but you are viewing {region.toUpperCase()} prices.
                </p>
              )}
          </div>
        )}

        {/* Character Name */}
        <div>
          <label htmlFor="order-character-name" className="block text-sm font-medium mb-1">
            Character Name <span className="text-red-400">*</span>
          </label>
          <input
            id="order-character-name"
            type="text"
            aria-required="true"
            aria-invalid={!!errors.character_name}
            aria-describedby={errors.character_name ? 'error-character-name' : undefined}
            className={`input w-full min-h-[44px] ${errors.character_name ? 'border-red-500' : ''}`}
            value={formData.character_name}
            onChange={(e) => onFieldChange('character_name', e.target.value)}
            placeholder="Your character name"
            maxLength={50}
          />
          {errors.character_name && (
            <span id="error-character-name" className="text-red-400 text-xs mt-1 flex items-center gap-1" role="alert">
              <span aria-hidden="true">⚠</span> {errors.character_name}
            </span>
          )}
        </div>

        {/* Realm */}
        <div>
          <label htmlFor="order-realm" className="block text-sm font-medium mb-1">
            Realm <span className="text-red-400">*</span>
          </label>
          <input
            id="order-realm"
            type="text"
            aria-required="true"
            aria-invalid={!!errors.character_realm}
            aria-describedby={errors.character_realm ? 'error-character-realm' : undefined}
            className={`input w-full min-h-[44px] ${errors.character_realm ? 'border-red-500' : ''}`}
            value={formData.character_realm}
            onChange={(e) => onFieldChange('character_realm', e.target.value)}
            placeholder="e.g., Illidan, Ragnaros"
            maxLength={50}
          />
          {errors.character_realm && (
            <span id="error-character-realm" className="text-red-400 text-xs mt-1 flex items-center gap-1" role="alert">
              <span aria-hidden="true">⚠</span> {errors.character_realm}
            </span>
          )}
        </div>

        {/* Class */}
        <div>
          <label htmlFor="order-class" className="block text-sm font-medium mb-1">
            Class (Optional)
          </label>
          <ClassSelect
            id="order-class"
            className="select w-full min-h-[44px]"
            value={formData.character_class}
            onChange={(key) => onFieldChange('character_class', key)}
          />
        </div>

        <Choice
          id="order-region" name="Region" options={regionOptions(regions)} value={formData.region} error={errors.region}
          onChange={(region) => onFieldChange('region', region)}
        />
        <Choice
          id="order-faction" name="Faction" options={FACTIONS} value={formData.faction} error={errors.faction}
          onChange={(faction) => onFieldChange('faction', faction)}
        />

        {characterUpdate && (
          <label className="flex items-center space-x-3 cursor-pointer min-h-[44px]">
            <input
              type="checkbox"
              className="w-5 h-5 accent-wow-gold shrink-0"
              checked={characterUpdate.isWanted}
              onChange={(e) => characterUpdate.onChange(e.target.checked)}
            />
            <span className="text-sm min-w-0 break-words">Save these changes in {characterUpdate.name} too</span>
          </label>
        )}

        {/* Service-Specific Options */}
        {service.options.length > 0 && (
          <div className="space-y-3 border-t border-gray-700 pt-4">
            <h3 className="text-sm font-medium text-gray-300">Service Options</h3>
            {service.options
              .sort((a, b) => a.sort_order - b.sort_order)
              .map((option) => {
                const optionError = errors[`option_${option.name}`]
                const optionId = `order-option-${option.name}`
                const errorId = `error-option-${option.id}` // a name can have spaces, and aria-describedby is split by them

                if (option.option_type === 'select') {
                  const choices = getSelectChoices(option.choices)
                  return (
                    <div key={option.id}>
                      <label htmlFor={optionId} className="block text-sm font-medium mb-1">
                        {option.name} {option.is_required && <span className="text-red-400">*</span>}
                      </label>
                      <select
                        id={optionId}
                        aria-required={option.is_required}
                        aria-invalid={!!optionError}
                        aria-describedby={optionError ? errorId : undefined}
                        className={`select w-full min-h-[44px] ${optionError ? 'border-red-500' : ''}`}
                        value={(formData.selected_options[option.name] as string) || ''}
                        onChange={(e) => onOptionChange(option.name, e.target.value)}
                      >
                        <option value="">Select {option.name}...</option>
                        {choices.map((choice) => (
                          <option key={choice.value} value={choice.value}>
                            {choice.label}
                            {modifierLabel(choice.price_modifier) && ` (${modifierLabel(choice.price_modifier)})`}
                          </option>
                        ))}
                      </select>
                      {optionError && (
                        <span id={errorId} className="text-red-400 text-xs mt-1 flex items-center gap-1" role="alert">
                          <span aria-hidden="true">⚠</span> {optionError}
                        </span>
                      )}
                    </div>
                  )
                }

                if (option.option_type === 'number') {
                  return (
                    <div key={option.id}>
                      <label htmlFor={optionId} className="block text-sm font-medium mb-1">
                        {option.name} {option.is_required && <span className="text-red-400">*</span>}
                        {option.price_per_unit !== null && (
                          <span className="text-xs text-wow-gold ml-1">({formatGold(option.price_per_unit)} per unit)</span>
                        )}
                      </label>
                      <input
                        id={optionId}
                        type="number"
                        aria-required={option.is_required}
                        aria-invalid={!!optionError}
                        aria-describedby={optionError ? errorId : undefined}
                        className={`input w-full min-h-[44px] ${optionError ? 'border-red-500' : ''}`}
                        value={(formData.selected_options[option.name] as number) || ''}
                        onChange={(e) => onOptionChange(option.name, e.target.value ? Number(e.target.value) : undefined)}
                        min={option.min_value ?? undefined}
                        max={option.max_value ?? undefined}
                        placeholder={
                          option.min_value !== null && option.max_value !== null
                            ? `${option.min_value} - ${option.max_value}`
                            : `Enter ${option.name}`
                        }
                      />
                      {optionError && (
                        <span id={errorId} className="text-red-400 text-xs mt-1 flex items-center gap-1" role="alert">
                          <span aria-hidden="true">⚠</span> {optionError}
                        </span>
                      )}
                    </div>
                  )
                }

                if (option.option_type === 'boolean') {
                  return (
                    <div key={option.id}>
                      <label className="flex items-center space-x-3 cursor-pointer min-h-[44px]">
                        <input
                          id={optionId}
                          type="checkbox"
                          aria-required={option.is_required}
                          aria-invalid={!!optionError}
                          aria-describedby={optionError ? errorId : undefined}
                          className="w-5 h-5 accent-wow-gold"
                          checked={!!formData.selected_options[option.name]}
                          onChange={(e) => onOptionChange(option.name, e.target.checked)}
                        />
                        <span className="text-sm font-medium">
                          {option.name} {option.is_required && <span className="text-red-400">*</span>}
                          {option.boolean_price !== null && (
                            <span className="text-wow-gold ml-1">(+{formatGold(option.boolean_price)})</span>
                          )}
                        </span>
                      </label>
                      {optionError && (
                        <span id={errorId} className="text-red-400 text-xs mt-1 flex items-center gap-1" role="alert">
                          <span aria-hidden="true">⚠</span> {optionError}
                        </span>
                      )}
                    </div>
                  )
                }

                return null
              })}
          </div>
        )}

        {/* Notes */}
        <div>
          <label htmlFor="order-notes" className="block text-sm font-medium mb-1">
            Additional Notes
          </label>
          <textarea
            id="order-notes"
            className="input w-full min-h-[80px]"
            value={formData.notes}
            onChange={(e) => onFieldChange('notes', e.target.value)}
            placeholder="Any special requests or information..."
            maxLength={2000}
          />
        </div>

        {/* The code of an affiliate or of a friend */}
        {asksForCode && (
          <div>
            <label htmlFor="order-referral" className="block text-sm font-medium mb-1">
              {friendCodes ? "Affiliate or friend's code (Optional)" : 'Affiliate code (Optional)'}
            </label>
            <input
              id="order-referral"
              type="text"
              className="input w-full min-h-[44px]"
              value={formData.referral_code}
              onChange={(e) => onFieldChange('referral_code', e.target.value.toUpperCase())}
              placeholder="Enter a code if you have one"
              maxLength={20}
              aria-invalid={codeProblem !== null}
              aria-describedby="order-referral-note"
            />
            <p
              id="order-referral-note"
              role="status"
              className={`text-xs mt-1 ${codeProblem ? 'text-red-400' : codeGives ? 'text-green-400' : 'text-gray-500'}`}
            >
              {codeProblem ?? codeGives ?? (friendCodes
                ? 'Did a friend or an affiliate give you their code? It only works before your first order.'
                : 'Did an affiliate give you their code? It only works before your first order.')}
            </p>
          </div>
        )}

        {/* API Error */}
        {apiError && (
          <div className="bg-red-500/20 border border-red-500 rounded p-3 text-red-400 text-sm" role="alert">
            {apiError}
          </div>
        )}

        <StillToChoose id="order-missing-options" names={missingOptions} />

        {/* Submit Buttons */}
        <div className="flex flex-col sm:flex-row gap-3 pt-4">
          <button
            type="button"
            onClick={onClose}
            className="btn-secondary flex-1 min-h-[44px]"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={isSubmitting || !canSubmit}
            aria-describedby={missingOptions.length > 0 ? 'order-missing-options' : undefined}
            className="btn-primary flex-1 min-h-[44px]"
          >
            {isSubmitting ? 'Creating...' : submitLabel}
          </button>
        </div>
      </form>
    </>
  )
}

export type { FormData, FormErrors }
