import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { customerApi, CreateReviewData } from '../services/api'

interface FeedbackSurveyProps {
  orderId: string
  orderStatus: string
  hasReview?: boolean
  onReviewSubmitted?: () => void
}

const StarRating = ({
  value,
  onChange,
  label,
}: {
  value: number
  onChange: (v: number) => void
  label: string
}) => {
  const [hoverValue, setHoverValue] = useState(0)

  return (
    <div className="flex flex-col gap-1">
      <span className="text-sm text-gray-400">{label}</span>
      <div className="flex gap-1">
        {[1, 2, 3, 4, 5].map((star) => (
          <button
            key={star}
            type="button"
            onClick={() => onChange(star)}
            onMouseEnter={() => setHoverValue(star)}
            onMouseLeave={() => setHoverValue(0)}
            className="text-2xl transition-transform hover:scale-110"
          >
            {star <= (hoverValue || value) ? '⭐' : '☆'}
          </button>
        ))}
      </div>
    </div>
  )
}

export default function FeedbackSurvey({ orderId, orderStatus, hasReview, onReviewSubmitted }: FeedbackSurveyProps) {
  const queryClient = useQueryClient()
  const [showForm, setShowForm] = useState(false)
  const [submitted, setSubmitted] = useState(false)

  const [formData, setFormData] = useState({
    rating: 0,
    communication_rating: 0,
    speed_rating: 0,
    skill_rating: 0,
    comment: '',
    would_recommend: true,
    is_public: true,
  })

  const submitReview = useMutation({
    mutationFn: (data: CreateReviewData) => customerApi.createReview(data),
    onSuccess: () => {
      setSubmitted(true)
      queryClient.invalidateQueries({ queryKey: ['reviews'] })
      queryClient.invalidateQueries({ queryKey: ['hasReview', orderId] })
      onReviewSubmitted?.()
    },
  })

  if (orderStatus !== 'completed' || hasReview) return null

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    if (formData.rating === 0) return

    submitReview.mutate({
      order_id: orderId,
      rating: formData.rating,
      comment: formData.comment || undefined,
      is_public: formData.is_public,
      communication_rating: formData.communication_rating || undefined,
      speed_rating: formData.speed_rating || undefined,
      skill_rating: formData.skill_rating || undefined,
      would_recommend: formData.would_recommend,
    })
  }

  if (submitted) {
    return (
      <div className="card p-6 text-center">
        <div className="text-4xl mb-4">🎉</div>
        <h3 className="text-xl font-bold text-wow-gold mb-2">Thank You!</h3>
        <p className="text-gray-400">Your feedback helps us improve our service.</p>
      </div>
    )
  }

  if (!showForm) {
    return (
      <div className="card p-6 text-center">
        <div className="text-4xl mb-4">📝</div>
        <h3 className="text-lg font-bold mb-2">How was your boost?</h3>
        <p className="text-gray-400 text-sm mb-4">
          Share your experience and help other customers
        </p>
        <button
          onClick={() => setShowForm(true)}
          className="btn-primary px-6 py-2"
        >
          Leave Feedback
        </button>
      </div>
    )
  }

  return (
    <div className="card p-6">
      <h3 className="text-lg font-bold mb-6 flex items-center gap-2">
        <span className="text-xl">📝</span>
        Rate Your Experience
      </h3>

      <form onSubmit={handleSubmit} className="space-y-6">
        {/* Overall Rating */}
        <div className="bg-midnight-void/50 rounded-lg p-4">
          <StarRating
            value={formData.rating}
            onChange={(v) => setFormData({ ...formData, rating: v })}
            label="Overall Rating *"
          />
        </div>

        {/* Detailed Ratings */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <StarRating
            value={formData.communication_rating}
            onChange={(v) => setFormData({ ...formData, communication_rating: v })}
            label="Communication"
          />
          <StarRating
            value={formData.speed_rating}
            onChange={(v) => setFormData({ ...formData, speed_rating: v })}
            label="Speed"
          />
          <StarRating
            value={formData.skill_rating}
            onChange={(v) => setFormData({ ...formData, skill_rating: v })}
            label="Skill Level"
          />
        </div>

        {/* Would Recommend */}
        <div>
          <span className="text-sm text-gray-400 block mb-2">Would you recommend this booster?</span>
          <div className="flex gap-4">
            <button
              type="button"
              onClick={() => setFormData({ ...formData, would_recommend: true })}
              className={`flex-1 py-3 rounded-lg border transition-colors ${
                formData.would_recommend
                  ? 'border-green-500 bg-green-500/20 text-green-400'
                  : 'border-gray-700 hover:border-gray-600'
              }`}
            >
              👍 Yes
            </button>
            <button
              type="button"
              onClick={() => setFormData({ ...formData, would_recommend: false })}
              className={`flex-1 py-3 rounded-lg border transition-colors ${
                !formData.would_recommend
                  ? 'border-red-500 bg-red-500/20 text-red-400'
                  : 'border-gray-700 hover:border-gray-600'
              }`}
            >
              👎 No
            </button>
          </div>
        </div>

        {/* Comment */}
        <div>
          <label className="text-sm text-gray-400 block mb-2">
            Comments (optional)
          </label>
          <textarea
            value={formData.comment}
            onChange={(e) => setFormData({ ...formData, comment: e.target.value })}
            placeholder="Tell us about your experience..."
            className="input w-full h-24 resize-none"
          />
        </div>

        {/* Public Toggle */}
        <div className="flex items-center justify-between">
          <span className="text-sm text-gray-400">Make review public</span>
          <button
            type="button"
            onClick={() => setFormData({ ...formData, is_public: !formData.is_public })}
            className={`w-12 h-6 rounded-full transition-colors ${
              formData.is_public ? 'bg-wow-gold' : 'bg-gray-700'
            }`}
          >
            <div
              className={`w-5 h-5 rounded-full bg-white transition-transform ${
                formData.is_public ? 'translate-x-6' : 'translate-x-0.5'
              }`}
            />
          </button>
        </div>

        {/* Submit */}
        <div className="flex gap-3">
          <button
            type="button"
            onClick={() => setShowForm(false)}
            className="btn-secondary flex-1"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={formData.rating === 0 || submitReview.isPending}
            className="btn-primary flex-1"
          >
            {submitReview.isPending ? 'Submitting...' : 'Submit Review'}
          </button>
        </div>
      </form>
    </div>
  )
}
