import type { Service, ServiceOption, ChoiceItem, SavedCharacter } from '../services/api'
import type { ReactNode } from 'react'
import { useFriendCodesTaken } from '../hooks/useConfig'
import Choice, { FACTIONS, regionOptions, StillToChoose, type Faction } from './Choice'
import ClassSelect from './ClassSelect'
import Field, { FieldError } from './ui/Field'
import type { Region } from '../types/region'
import { characterIn, formatGold } from '../utils/format'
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
  submitLabel: string
  canSubmit: boolean
  /** Required choices that the customer has not made yet. */
  /** What they have not said yet, of all that it asks for. */
  missing: string[]
  /** Whoever has ordered before is not asked for a code: no new one is taken. */
  asksForCode: boolean
  /** Why the code cannot be used, and what it gives if it can. Null until the API says it. */
  codeProblem: string | null
  codeGives: string | null
  apiError: string | null
  onSubmit: (e: React.FormEvent<HTMLFormElement>) => void
  onClose: () => void
  isSubmitting: boolean
  reorderData?: { from: string } | null
  /** The saved character that they changed here, and if the change is for its next orders too. Null: it is as it was. */
  characterUpdate: { name: string; isWanted: boolean; onChange: (isWanted: boolean) => void } | null
  /** The ticks to pay with a balance, and the sum that goes right over the button. */
  balances: ReactNode
  sum: ReactNode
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
  submitLabel,
  canSubmit,
  missing,
  asksForCode,
  codeProblem,
  codeGives,
  apiError,
  onSubmit,
  onClose,
  isSubmitting,
  reorderData,
  characterUpdate,
  balances,
  sum,
}: OrderFormFieldsProps) {
  const friendCodes = useFriendCodesTaken()
  const box = 'min-h-[44px] aria-invalid:border-red-500'

  return (
    <>
      {/* Reorder Info Banner */}
      {reorderData && (
        <div className="bg-blue-500/10 border border-blue-500/30 rounded-lg p-3 mb-4 text-sm text-blue-300 break-words" data-testid="reorder-banner">
          Reordering from {reorderData.from}. Prices reflect current rates.
        </div>
      )}

      <form onSubmit={onSubmit} className="space-y-4" noValidate>
        {/* Saved Character Selector */}
        {isAuthenticated && savedCharacters.length > 0 && (
          <Field
            label="Saved Character" warn
            hint={selectedCharacterId && selectedCharacterSnapshot && selectedCharacterSnapshot.region !== region
              && `This character is on ${selectedCharacterSnapshot.region.toUpperCase()}, and the prices are the ones of ${region.toUpperCase()}.`}
          >
            {(control) => (
              <select {...control} className={`select ${box}`} value={selectedCharacterId || ''} onChange={(e) => onCharacterSelect(e.target.value)}>
                <option value="">New Character</option>
                {savedCharacters.map((char) => <option key={char.id} value={char.id}>{characterIn(char)}{char.is_default && ', default'}</option>)}
              </select>
            )}
          </Field>
        )}

        <Field label="Character Name" required error={errors.character_name}>
          {(control) => (
            <input
              {...control} type="text" className={`input ${box}`} value={formData.character_name} onChange={(e) => onFieldChange('character_name', e.target.value)}
              placeholder="Your character name" maxLength={50}
            />
          )}
        </Field>
        <Field label="Realm" required error={errors.character_realm}>
          {(control) => (
            <input
              {...control} type="text" className={`input ${box}`} value={formData.character_realm} onChange={(e) => onFieldChange('character_realm', e.target.value)}
              placeholder="e.g., Illidan, Ragnaros" maxLength={50}
            />
          )}
        </Field>
        <Field label="Class" optional>
          {(control) => (
            <ClassSelect {...control} className={`select ${box}`} value={formData.character_class} onChange={(key) => onFieldChange('character_class', key)} />
          )}
        </Field>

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
                const field = { label: option.name, required: option.is_required, optional: !option.is_required, error: optionError }

                if (option.option_type === 'select') {
                  return (
                    <Field key={option.id} {...field}>
                      {(control) => (
                        <select
                          {...control} className={`select ${box}`} value={(formData.selected_options[option.name] as string) || ''}
                          onChange={(e) => onOptionChange(option.name, e.target.value)}
                        >
                          <option value="">Choose {option.name}</option>
                          {getSelectChoices(option.choices).map((choice) => (
                            <option key={choice.value} value={choice.value}>
                              {choice.label}
                              {modifierLabel(choice.price_modifier) && ` (${modifierLabel(choice.price_modifier)})`}
                            </option>
                          ))}
                        </select>
                      )}
                    </Field>
                  )
                }

                if (option.option_type === 'number') {
                  return (
                    <Field key={option.id} {...field} hint={option.price_per_unit !== null && `${formatGold(option.price_per_unit)} per unit`}>
                      {(control) => (
                        <input
                          {...control} type="number" className={`input ${box}`} value={(formData.selected_options[option.name] as number) || ''}
                          onChange={(e) => onOptionChange(option.name, e.target.value ? Number(e.target.value) : undefined)}
                          min={option.min_value ?? undefined} max={option.max_value ?? undefined}
                          placeholder={option.min_value !== null && option.max_value !== null ? `${option.min_value} - ${option.max_value}` : undefined}
                        />
                      )}
                    </Field>
                  )
                }

                if (option.option_type === 'boolean') {
                  const errorId = `error-option-${option.id}` // a name can have spaces, and aria-describedby is split by them
                  return (
                    <div key={option.id}>
                      <label className="flex items-center gap-3 cursor-pointer min-h-[44px]">
                        <input
                          type="checkbox"
                          aria-required={option.is_required}
                          aria-invalid={!!optionError}
                          aria-describedby={optionError ? errorId : undefined}
                          className="w-5 h-5 shrink-0"
                          checked={!!formData.selected_options[option.name]}
                          onChange={(e) => onOptionChange(option.name, e.target.checked)}
                        />
                        <span className="text-sm font-medium">
                          {option.name}{option.is_required && <span className="text-red-400" aria-hidden="true"> *</span>}
                          {option.boolean_price !== null && <span className="font-normal text-gray-400"> (+{formatGold(option.boolean_price)})</span>}
                        </span>
                      </label>
                      {optionError && <FieldError id={errorId}>{optionError}</FieldError>}
                    </div>
                  )
                }

                return null
              })}
          </div>
        )}

        <Field label="Additional Notes" optional>
          {(control) => (
            <textarea
              {...control} className="input min-h-[80px]" value={formData.notes} onChange={(e) => onFieldChange('notes', e.target.value)}
              placeholder="Any special requests or information..." maxLength={2000}
            />
          )}
        </Field>

        {/* The code of an affiliate or of a friend */}
        {asksForCode && (
          <Field label={friendCodes ? "Affiliate or friend's code" : 'Affiliate code'} optional error={codeProblem ?? undefined} hint={!codeProblem && (
            <span role="status" className={codeGives ? 'text-green-400' : ''}>
              {codeGives ?? (friendCodes
                ? 'Did a friend or an affiliate give you their code? It only works before your first order.'
                : 'Did an affiliate give you their code? It only works before your first order.')}
            </span>
          )}>
            {(control) => (
              <input
                {...control} type="text" className={`input ${box}`} value={formData.referral_code}
                onChange={(e) => onFieldChange('referral_code', e.target.value.toUpperCase())} placeholder="Enter a code if you have one" maxLength={20}
              />
            )}
          </Field>
        )}

        {balances}

        {/* API Error */}
        {apiError && (
          <div className="bg-red-500/20 border border-red-500 rounded p-3 text-red-400 text-sm" role="alert">
            {apiError}
          </div>
        )}

        <StillToChoose id="order-missing" names={missing} />
        {sum}

        {/* Submit Buttons */}
        <div className="flex flex-col-reverse sm:flex-row gap-3">
          <button
            type="button"
            onClick={onClose}
            className="btn-secondary sm:flex-1"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={isSubmitting || !canSubmit}
            aria-describedby={missing.length > 0 ? 'order-missing' : undefined}
            className="btn-primary sm:flex-1"
          >
            {isSubmitting ? 'Creating...' : submitLabel}
          </button>
        </div>
      </form>
    </>
  )
}

export type { FormData, FormErrors }
