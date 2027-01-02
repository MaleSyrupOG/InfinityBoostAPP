import type { ChangeEvent, FormEvent, ReactNode } from 'react'
import { useMutation } from '@tanstack/react-query'
import { applicationsApi, SPECIALTIES, type SentApplications } from '../services/api'
import type { Region } from '../types/region'
import { apiReason } from '../utils/apiError'
import { ASKS, CAN_BE_EMPTY, hintOf, LONGEST, LONGEST_COMMUNITIES, SHORTEST, WORDS, type Asked, type Kind } from '../utils/applications'
import Choice, { regionOptions, StillToChoose } from './Choice'

/** What somebody has written. It is of the page: it stays when they change what they apply for. */
export interface Written extends Record<Exclude<Asked, 'region' | 'specialties'>, string> {
  region: Region | ''
  specialties: string[]
}
/** Nothing is chosen for them. */
export const NOTHING: Written = {
  character_name: '', character_realm: '', region: '', experience_description: '', hours_per_week: '', specialties: [], raiderio_url: '',
  warcraftlogs_url: '', languages: '', previous_communities: '', why_join: '',
}

interface ApplicationFormProps {
  /** What they apply for: what both ask is once, and then the part of each one. */
  kinds: Kind[]
  written: Written
  onWrite: (change: Partial<Written>) => void
  onSent: (saved: SentApplications) => void
  /** One of them can have been sent from Discord meanwhile. */
  onRefused: () => void
}

/** The form to be a booster, an advertiser or both. The one of Discord asks the same (bot/apply_form.py). */
export default function ApplicationForm({ kinds, written, onWrite, onSent, onRefused }: ApplicationFormProps) {
  const send = useMutation({
    mutationFn: () => applicationsApi.send({
      character_name: written.character_name,
      character_realm: written.character_realm,
      region: written.region.toUpperCase(),
      experience_description: written.experience_description,
      hours_per_week: Number(written.hours_per_week),
      booster: kinds.includes('booster')
        ? { specialties: written.specialties, raiderio_url: written.raiderio_url.trim() || null, warcraftlogs_url: written.warcraftlogs_url.trim() || null } : null,
      advertiser: kinds.includes('advertiser') ? {
        languages: written.languages.split(',').map((one) => one.trim()).filter(Boolean),
        previous_communities: written.previous_communities.trim() || null, why_join: written.why_join,
      } : null,
    }),
    onSuccess: ({ data }) => onSent(data),
    onError: onRefused,
  })

  // In the order of the form
  const left = [...ASKS.about, ...kinds.flatMap((kind): readonly Asked[] => ASKS[kind])]
    .filter((name) => !CAN_BE_EMPTY.includes(name) && !String(written[name]).trim()).map((name) => WORDS[name])
  /** What every box has. The browser says what does not fit in one, and where: a text that is too short, or too many hours. */
  const box = (name: Exclude<Asked, 'region' | 'specialties'>) => ({
    id: name, name, required: !CAN_BE_EMPTY.includes(name), value: written[name], className: 'input', 'aria-describedby': hintOf(name) && `${name}-hint`,
    onChange: ({ target }: ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => onWrite({ [name]: target.value }),
  })
  const pick = (one: string) => onWrite({
    specialties: written.specialties.includes(one) ? written.specialties.filter((each) => each !== one) : [...written.specialties, one],
  })

  return (
    <form
      aria-label="Application"
      className="space-y-8"
      onSubmit={(event: FormEvent) => {
        event.preventDefault()
        if (!left.length) send.mutate()
      }}
    >
      <Part title={WORDS.about_part}>
        <Question name="character_name"><input {...box('character_name')} type="text" maxLength={50} /></Question>
        <Question name="character_realm"><input {...box('character_realm')} type="text" maxLength={50} /></Question>
        <div className="sm:col-span-2">
          <Choice id="region" name={WORDS.region} options={regionOptions()} value={written.region} onChange={(region) => onWrite({ region })} />
        </div>
        <Question name="experience_description" isWide>
          <textarea {...box('experience_description')} rows={4} minLength={SHORTEST} maxLength={LONGEST} />
        </Question>
        <Question name="hours_per_week"><input {...box('hours_per_week')} type="number" min={1} max={168} step={1} /></Question>
      </Part>

      {kinds.includes('booster') && (
        <Part title={WORDS.booster_part}>
          <fieldset className="sm:col-span-2" aria-describedby="specialties-hint">
            <legend className="block text-sm font-medium mb-1">{WORDS.specialties} <Required /></legend>
            <div className="flex flex-wrap gap-x-4">
              {SPECIALTIES.map(({ value, label }) => (
                <label key={value} className="flex items-center space-x-2 cursor-pointer min-h-[44px]">
                  <input
                    type="checkbox"
                    checked={written.specialties.includes(value)}
                    onChange={() => pick(value)}
                    className="accent-wow-gold w-5 h-5"
                  />
                  <span>{label}</span>
                </label>
              ))}
            </div>
            <p id="specialties-hint" className="text-xs text-gray-500">{WORDS.specialties_hint}</p>
          </fieldset>
          {/* https:// can be missing, which the browser would stop in a box of an address */}
          <Question name="raiderio_url"><input {...box('raiderio_url')} type="text" inputMode="url" maxLength={300} /></Question>
          <Question name="warcraftlogs_url"><input {...box('warcraftlogs_url')} type="text" inputMode="url" maxLength={300} /></Question>
        </Part>
      )}

      {kinds.includes('advertiser') && (
        <Part title={WORDS.advertiser_part}>
          <Question name="languages"><input {...box('languages')} type="text" maxLength={200} /></Question>
          <Question name="previous_communities">
            <input {...box('previous_communities')} type="text" maxLength={LONGEST_COMMUNITIES} />
          </Question>
          <Question name="why_join" isWide><textarea {...box('why_join')} rows={4} minLength={SHORTEST} maxLength={LONGEST} /></Question>
        </Part>
      )}

      <div className="space-y-3">
        <StillToChoose id="left" names={left} />
        {send.isError && <p role="alert" className="text-sm text-red-400">{apiReason(send.error, WORDS.failed)}</p>}
        <button
          type="submit"
          disabled={left.length > 0 || send.isPending}
          aria-describedby={left.length ? 'left' : undefined}
          className="btn-primary w-full sm:w-auto disabled:opacity-50"
        >
          {send.isPending ? 'Submitting...' : kinds.length > 1 ? WORDS.send_both : WORDS.send}
        </button>
      </div>
    </form>
  )
}

const Required = () => <span aria-hidden="true" className="text-red-400">*</span>

function Part({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section>
      <h3 className="text-lg font-bold mb-3">{title}</h3>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">{children}</div>
    </section>
  )
}

function Question({ name, isWide, children }: { name: Asked; isWide?: boolean; children: ReactNode }) {
  const hint = hintOf(name)
  return (
    <div className={isWide ? 'sm:col-span-2' : ''}>
      <label htmlFor={name} className="block text-sm font-medium mb-1">{WORDS[name]} {!CAN_BE_EMPTY.includes(name) && <Required />}</label>
      {children}
      {hint && <p id={`${name}-hint`} className="text-xs text-gray-500 mt-1">{hint}</p>}
    </div>
  )
}
