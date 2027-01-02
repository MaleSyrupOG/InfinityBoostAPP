import { useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Pencil, Star, ThumbsDown, ThumbsUp } from 'lucide-react'
import { toast } from 'sonner'
import { customerApi, type CreateReviewData, type Review } from '../services/api'
import { apiReason } from '../utils/apiError'
import { formatDate } from '../utils/format'
import { LEAVE_A_REVIEW } from '../utils/status'
import { StillToChoose } from './Choice'
import StarRating from './StarRating'
import Field from './ui/Field'
import Modal from './ui/Modal'
import { FailedQuery } from './ui/QueryError'

interface FeedbackSurveyProps {
  orderId: string
  orderStatus: string
  /** How many boosters did the order. The review counts for all of them. */
  boosters: number
  hasReview?: boolean
  onReviewSubmitted?: () => void
}

/** The stars that somebody gives. Each one says how many it is, and the ones up to the chosen one are full. */
function Stars({ name, required = false, value, onChange, size = 24, className = '' }: {
  name: string; required?: boolean; value: number; onChange: (stars: number) => void; size?: number; className?: string
}) {
  const [over, setOver] = useState(0), full = over || value
  return (
    <div role="group" aria-label={name} className={`flex flex-wrap items-center gap-x-3 ${className}`}>
      <span className="text-sm font-medium">
        {name}{required ? <span className="text-red-400" aria-hidden="true"> *</span> : <span className="font-normal text-gray-400"> (optional)</span>}
      </span>
      <span className="flex max-sm:-ml-2.5" onMouseLeave={() => setOver(0)}>
        {[1, 2, 3, 4, 5].map((star) => (
          <button
            key={star} type="button" aria-label={`${star} of 5 stars`} aria-pressed={star === value}
            onClick={() => onChange(star)} onMouseEnter={() => setOver(star)}
            className={`w-11 h-11 flex items-center justify-center rounded-lg focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-midnight-ethereal ${star <= full ? 'text-wow-gold' : 'text-gray-500'}`}
          >
            <Star size={size} fill={star <= full ? 'currentColor' : 'none'} aria-hidden="true" />
          </button>
        ))}
      </span>
    </div>
  )
}

const HOW_GOOD = ['', 'Poor', 'Fair', 'Good', 'Great', 'Excellent']
const EMPTY = { rating: 0, communication_rating: 0, speed_rating: 0, skill_rating: 0, comment: '', would_recommend: true, is_public: true }
type Written = typeof EMPTY

const written = (review: Review): Written => ({
  rating: review.rating, communication_rating: review.communication_rating || 0, speed_rating: review.speed_rating || 0, skill_rating: review.skill_rating || 0,
  comment: review.comment || '', would_recommend: review.would_recommend ?? true, is_public: review.is_public,
})
/** What was not said is left out, but for the comment: one that they emptied is taken off the review. */
const toSend = ({ communication_rating, speed_rating, skill_rating, comment, ...rest }: Written): Omit<CreateReviewData, 'order_id'> => ({
  ...rest, comment: comment.trim() || null, communication_rating: communication_rating || undefined, speed_rating: speed_rating || undefined, skill_rating: skill_rating || undefined,
})

export default function FeedbackSurvey({ orderId, orderStatus, boosters, hasReview, onReviewSubmitted }: FeedbackSurveyProps) {
  const queryClient = useQueryClient()
  const [isOpen, setIsOpen] = useState(false)
  // What they have written and is not sent. It stays while the window is closed
  const [draft, setDraft] = useState<Written | null>(null)

  const reviewQuery = useQuery({
    queryKey: ['orderReview', orderId],
    queryFn: async () => (await customerApi.getOrderReview(orderId)).data as Review,
    enabled: !!hasReview && orderStatus === 'completed',
  })
  const review = reviewQuery.data

  const send = useMutation({
    mutationFn: async (data: Written) => {
      if (review) await customerApi.updateReview(review.id, toSend(data))
      else await customerApi.createReview({ order_id: orderId, ...toSend(data) })
    },
    onSuccess: () => {
      toast.success(review ? 'Review updated' : 'Review sent')
      setIsOpen(false)
      setDraft(null)
      // Home is in this same page of the browser, with the review and the average of each booster
      for (const key of [['hasReview', orderId], ['orderReview', orderId], ['public-reviews-marquee'], ['boosters']]) queryClient.invalidateQueries({ queryKey: key })
      onReviewSubmitted?.()
    },
  })

  if (orderStatus !== 'completed') return null

  const form = draft ?? (review ? written(review) : EMPTY)
  const change = (what: Partial<Written>) => setDraft({ ...form, ...what })
  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (form.rating > 0) send.mutate(form)
  }
  const close = () => {
    setIsOpen(false)
    if (send.isError) send.reset()  // one that is on its way goes on, and is not sent twice
  }

  return (
    <>
      {hasReview && review ? (
        <div className="card p-4 sm:p-6">
          <div className="flex items-start justify-between gap-3">
            <div>
              <h3 className="text-lg font-bold mb-1">Your Review</h3>
              <StarRating rating={review.rating} size={18} />
            </div>
            <button type="button" onClick={() => setIsOpen(true)} className="min-h-[44px] shrink-0 inline-flex items-center gap-1.5 text-sm font-medium text-wow-gold hover:underline">
              <Pencil size={14} aria-hidden="true" /> Edit Review
            </button>
          </div>
          {review.comment && <p className="text-gray-300 text-sm mt-2 break-words">{review.comment}</p>}
          {review.updated_at && <p className="text-xs text-gray-400 mt-2">Edited {formatDate(review.updated_at)}</p>}
        </div>
      ) : hasReview ? reviewQuery.isLoadingError && <FailedQuery query={reviewQuery} what="your review" /> : !send.isSuccess && ( // nothing opens by itself
        <div className="card p-4 sm:p-6 flex flex-col sm:flex-row items-center gap-4">
          <div className="text-center sm:text-left flex-1">
            <h3 className="text-lg font-bold mb-1">How was your experience?</h3>
            <p className="text-gray-400 text-sm">Your review helps us improve and reward great boosters.</p>
          </div>
          <button type="button" onClick={() => setIsOpen(true)} className="btn-primary whitespace-nowrap">{LEAVE_A_REVIEW}</button>
        </div>
      )}

      <Modal isOpen={isOpen} onClose={close} title={review ? 'Edit Your Review' : LEAVE_A_REVIEW} width="lg">
        {boosters > 1 && <p className="text-sm text-gray-300 mb-4">A team of {boosters} did your order. Your review counts for all of them.</p>}

        <form onSubmit={submit} className="space-y-5">
          <div className="border border-wow-gold/20 bg-wow-gold/5 rounded-lg p-4">
            <Stars name="Overall Rating" required value={form.rating} onChange={(rating) => change({ rating })} size={32} className="flex-col gap-y-1" />
            <p role="status" className="min-h-5 text-center text-wow-gold text-sm">{HOW_GOOD[form.rating]}</p>
          </div>

          <div>
            {([['Communication', 'communication_rating'], ['Speed', 'speed_rating'], ['Skill', 'skill_rating']] as const).map(([name, field]) => (
              <Stars key={field} name={name} value={form[field]} onChange={(stars) => change({ [field]: stars })} className="justify-between max-sm:flex-col max-sm:items-start" />
            ))}
          </div>

          <fieldset>
            <legend className="text-sm font-medium mb-2">Would you recommend this {boosters > 1 ? 'team' : 'booster'}?</legend>
            <div className="flex gap-3">
              {([[true, 'Yes', ThumbsUp, 'border-green-500 bg-green-500/10 text-green-400'], [false, 'No', ThumbsDown, 'border-red-500 bg-red-500/10 text-red-400']] as const).map(([says, name, Icon, chosen]) => (
                <button
                  key={name} type="button" aria-pressed={form.would_recommend === says} onClick={() => change({ would_recommend: says })}
                  className={`flex-1 min-h-[44px] rounded-lg border-2 inline-flex items-center justify-center gap-2 transition-colors ${
                    form.would_recommend === says ? chosen : 'border-gray-700 text-gray-400 hover:border-gray-600'
                  }`}
                >
                  <Icon size={18} aria-hidden="true" /> {name}
                </button>
              ))}
            </div>
          </fieldset>

          <Field label="Your Comment" optional>
            {(control) => (
              <textarea {...control} value={form.comment} onChange={(e) => change({ comment: e.target.value })} placeholder="What did you like? Any suggestions?" className="input h-24 resize-none" />
            )}
          </Field>

          <label className="flex items-center gap-3 min-h-[44px] cursor-pointer">
            <input type="checkbox" className="w-5 h-5 shrink-0" checked={form.is_public} onChange={(e) => change({ is_public: e.target.checked })} />
            <span>
              <span className="block text-sm font-medium">Show on Website</span>
              <span className="block text-xs text-gray-400">Help others find great boosters</span>
            </span>
          </label>

          {send.isError && <p role="alert" className="text-sm text-red-400">{apiReason(send.error, 'Your review could not be sent. Please try again.')}</p>}
          <StillToChoose id="review-missing" names={[!form.rating && 'Overall Rating']} />
          <div className="flex gap-3">
            <button type="button" onClick={close} className="btn-secondary flex-1 px-3">{review ? 'Cancel' : 'Maybe Later'}</button>
            <button type="submit" disabled={form.rating === 0 || send.isPending} aria-describedby={form.rating ? undefined : 'review-missing'} className="btn-primary flex-1 px-3">
              {send.isPending ? 'Sending...' : review ? 'Update Review' : 'Submit Review'}
            </button>
          </div>
        </form>
      </Modal>
    </>
  )
}
