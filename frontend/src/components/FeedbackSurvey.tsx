import { useState, useEffect } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { customerApi, CreateReviewData } from '../services/api'

interface FeedbackSurveyProps {
  orderId: string
  orderStatus: string
  hasReview?: boolean
  onReviewSubmitted?: () => void
  autoPopup?: boolean
}

// Animated Star component with smooth transitions
const Star = ({
  filled,
  hovered,
  onClick,
  onMouseEnter,
  onMouseLeave,
  size = 32,
}: {
  filled: boolean
  hovered: boolean
  onClick: () => void
  onMouseEnter: () => void
  onMouseLeave: () => void
  size?: number
}) => {
  const isActive = filled || hovered

  return (
    <button
      type="button"
      onClick={onClick}
      onMouseEnter={onMouseEnter}
      onMouseLeave={onMouseLeave}
      className="focus:outline-none transition-all duration-200 ease-out"
      style={{
        transform: isActive ? 'scale(1.15)' : 'scale(1)',
      }}
    >
      <svg
        width={size}
        height={size}
        viewBox="0 0 24 24"
        className="transition-all duration-200 ease-out"
        style={{
          filter: isActive ? 'drop-shadow(0 0 8px rgba(255, 215, 0, 0.6))' : 'none',
        }}
      >
        <path
          d="M12 2l3.09 6.26L22 9.27l-5 4.87 1.18 6.88L12 17.77l-6.18 3.25L7 14.14 2 9.27l6.91-1.01L12 2z"
          fill={isActive ? '#FFD700' : 'transparent'}
          stroke={isActive ? '#FFD700' : '#4B5563'}
          strokeWidth="1.5"
          strokeLinecap="round"
          strokeLinejoin="round"
          className="transition-all duration-200 ease-out"
        />
      </svg>
    </button>
  )
}

const StarRating = ({
  value,
  onChange,
  label,
  size = 32,
}: {
  value: number
  onChange: (v: number) => void
  label: string
  size?: number
}) => {
  const [hoverValue, setHoverValue] = useState(0)

  return (
    <div className="flex flex-col gap-2">
      <span className="text-sm text-gray-400 font-medium">{label}</span>
      <div className="flex gap-1">
        {[1, 2, 3, 4, 5].map((star) => (
          <Star
            key={star}
            filled={star <= value}
            hovered={star <= hoverValue && hoverValue > value}
            onClick={() => onChange(star)}
            onMouseEnter={() => setHoverValue(star)}
            onMouseLeave={() => setHoverValue(0)}
            size={size}
          />
        ))}
      </div>
    </div>
  )
}

// Modal backdrop
const Modal = ({
  isOpen,
  onClose,
  children,
}: {
  isOpen: boolean
  onClose: () => void
  children: React.ReactNode
}) => {
  useEffect(() => {
    if (isOpen) {
      document.body.style.overflow = 'hidden'
    } else {
      document.body.style.overflow = ''
    }
    return () => {
      document.body.style.overflow = ''
    }
  }, [isOpen])

  if (!isOpen) return null

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
      {/* Backdrop */}
      <div
        className="absolute inset-0 bg-black/70 backdrop-blur-sm animate-fade-in"
        onClick={onClose}
      />
      {/* Modal content */}
      <div className="relative bg-wow-card border border-gray-700 rounded-2xl shadow-2xl max-w-lg w-full max-h-[90vh] overflow-y-auto animate-slide-up">
        {children}
      </div>
    </div>
  )
}

export default function FeedbackSurvey({
  orderId,
  orderStatus,
  hasReview,
  onReviewSubmitted,
  autoPopup = true,
}: FeedbackSurveyProps) {
  const queryClient = useQueryClient()
  const [showModal, setShowModal] = useState(false)
  const [submitted, setSubmitted] = useState(false)
  const [dismissed, setDismissed] = useState(false)

  const [formData, setFormData] = useState({
    rating: 0,
    communication_rating: 0,
    speed_rating: 0,
    skill_rating: 0,
    comment: '',
    would_recommend: true,
    is_public: true,
  })

  // Auto-popup for completed orders
  useEffect(() => {
    if (
      autoPopup &&
      orderStatus === 'completed' &&
      !hasReview &&
      !submitted &&
      !dismissed
    ) {
      // Small delay for better UX
      const timer = setTimeout(() => setShowModal(true), 800)
      return () => clearTimeout(timer)
    }
  }, [orderStatus, hasReview, submitted, dismissed, autoPopup])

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

  const handleClose = () => {
    setShowModal(false)
    setDismissed(true)
  }

  // Success state in modal
  if (submitted && showModal) {
    return (
      <Modal isOpen={showModal} onClose={() => setShowModal(false)}>
        <div className="p-8 text-center">
          <div className="w-20 h-20 mx-auto mb-6 bg-gradient-to-br from-wow-gold to-yellow-600 rounded-full flex items-center justify-center animate-bounce-in">
            <svg className="w-10 h-10 text-black" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={3} d="M5 13l4 4L19 7" />
            </svg>
          </div>
          <h3 className="text-2xl font-bold text-wow-gold mb-3">Thank You!</h3>
          <p className="text-gray-400 mb-6">
            Your feedback helps us maintain high-quality service and reward our best boosters.
          </p>
          <button
            onClick={() => setShowModal(false)}
            className="btn-primary px-8 py-3"
          >
            Close
          </button>
        </div>
      </Modal>
    )
  }

  // Inline prompt (shown when modal is dismissed or not auto-popup)
  if (!showModal && !submitted) {
    return (
      <div className="card p-6">
        <div className="flex flex-col sm:flex-row items-center gap-4">
          <div className="w-14 h-14 bg-gradient-to-br from-wow-gold/20 to-yellow-600/20 rounded-full flex items-center justify-center flex-shrink-0">
            <svg className="w-7 h-7 text-wow-gold" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M11.049 2.927c.3-.921 1.603-.921 1.902 0l1.519 4.674a1 1 0 00.95.69h4.915c.969 0 1.371 1.24.588 1.81l-3.976 2.888a1 1 0 00-.363 1.118l1.518 4.674c.3.922-.755 1.688-1.538 1.118l-3.976-2.888a1 1 0 00-1.176 0l-3.976 2.888c-.783.57-1.838-.197-1.538-1.118l1.518-4.674a1 1 0 00-.363-1.118l-3.976-2.888c-.784-.57-.38-1.81.588-1.81h4.914a1 1 0 00.951-.69l1.519-4.674z" />
            </svg>
          </div>
          <div className="text-center sm:text-left flex-1">
            <h3 className="text-lg font-bold mb-1">How was your experience?</h3>
            <p className="text-gray-400 text-sm">
              Your feedback helps us improve and reward great boosters
            </p>
          </div>
          <button
            onClick={() => setShowModal(true)}
            className="btn-primary px-6 py-2.5 whitespace-nowrap"
          >
            Rate Now
          </button>
        </div>
      </div>
    )
  }

  // Main feedback modal
  return (
    <Modal isOpen={showModal} onClose={handleClose}>
      <div className="p-6">
        {/* Header */}
        <div className="flex items-center justify-between mb-6">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 bg-gradient-to-br from-wow-gold/20 to-yellow-600/20 rounded-full flex items-center justify-center">
              <svg className="w-5 h-5 text-wow-gold" fill="currentColor" viewBox="0 0 24 24">
                <path d="M12 2l3.09 6.26L22 9.27l-5 4.87 1.18 6.88L12 17.77l-6.18 3.25L7 14.14 2 9.27l6.91-1.01L12 2z" />
              </svg>
            </div>
            <h3 className="text-xl font-bold">Rate Your Experience</h3>
          </div>
          <button
            onClick={handleClose}
            className="text-gray-400 hover:text-white transition-colors p-1"
          >
            <svg className="w-6 h-6" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
            </svg>
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-6">
          {/* Overall Rating - Prominent */}
          <div className="bg-gradient-to-br from-wow-gold/5 to-transparent border border-wow-gold/20 rounded-xl p-5 text-center">
            <p className="text-sm text-gray-400 mb-3">Overall Rating</p>
            <div className="flex justify-center">
              <StarRating
                value={formData.rating}
                onChange={(v) => setFormData({ ...formData, rating: v })}
                label=""
                size={40}
              />
            </div>
            {formData.rating > 0 && (
              <p className="text-wow-gold text-sm mt-2 animate-fade-in">
                {formData.rating === 5 && 'Excellent!'}
                {formData.rating === 4 && 'Great!'}
                {formData.rating === 3 && 'Good'}
                {formData.rating === 2 && 'Fair'}
                {formData.rating === 1 && 'Poor'}
              </p>
            )}
          </div>

          {/* Detailed Ratings */}
          <div className="grid grid-cols-3 gap-4">
            <div className="text-center">
              <StarRating
                value={formData.communication_rating}
                onChange={(v) => setFormData({ ...formData, communication_rating: v })}
                label="Communication"
                size={24}
              />
            </div>
            <div className="text-center">
              <StarRating
                value={formData.speed_rating}
                onChange={(v) => setFormData({ ...formData, speed_rating: v })}
                label="Speed"
                size={24}
              />
            </div>
            <div className="text-center">
              <StarRating
                value={formData.skill_rating}
                onChange={(v) => setFormData({ ...formData, skill_rating: v })}
                label="Skill"
                size={24}
              />
            </div>
          </div>

          {/* Would Recommend */}
          <div>
            <p className="text-sm text-gray-400 mb-3">Would you recommend this booster?</p>
            <div className="flex gap-3">
              <button
                type="button"
                onClick={() => setFormData({ ...formData, would_recommend: true })}
                className={`flex-1 py-3 rounded-xl border-2 transition-all duration-200 flex items-center justify-center gap-2 ${
                  formData.would_recommend
                    ? 'border-green-500 bg-green-500/10 text-green-400 shadow-lg shadow-green-500/20'
                    : 'border-gray-700 text-gray-400 hover:border-gray-600'
                }`}
              >
                <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M14 10h4.764a2 2 0 011.789 2.894l-3.5 7A2 2 0 0115.263 21h-4.017c-.163 0-.326-.02-.485-.06L7 20m7-10V5a2 2 0 00-2-2h-.095c-.5 0-.905.405-.905.905 0 .714-.211 1.412-.608 2.006L7 11v9m7-10h-2M7 20H5a2 2 0 01-2-2v-6a2 2 0 012-2h2.5" />
                </svg>
                Yes
              </button>
              <button
                type="button"
                onClick={() => setFormData({ ...formData, would_recommend: false })}
                className={`flex-1 py-3 rounded-xl border-2 transition-all duration-200 flex items-center justify-center gap-2 ${
                  !formData.would_recommend
                    ? 'border-red-500 bg-red-500/10 text-red-400 shadow-lg shadow-red-500/20'
                    : 'border-gray-700 text-gray-400 hover:border-gray-600'
                }`}
              >
                <svg className="w-5 h-5 rotate-180" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M14 10h4.764a2 2 0 011.789 2.894l-3.5 7A2 2 0 0115.263 21h-4.017c-.163 0-.326-.02-.485-.06L7 20m7-10V5a2 2 0 00-2-2h-.095c-.5 0-.905.405-.905.905 0 .714-.211 1.412-.608 2.006L7 11v9m7-10h-2M7 20H5a2 2 0 01-2-2v-6a2 2 0 012-2h2.5" />
                </svg>
                No
              </button>
            </div>
          </div>

          {/* Comment */}
          <div>
            <label className="text-sm text-gray-400 block mb-2">
              Share your thoughts (optional)
            </label>
            <textarea
              value={formData.comment}
              onChange={(e) => setFormData({ ...formData, comment: e.target.value })}
              placeholder="What did you like? Any suggestions?"
              className="input w-full h-24 resize-none"
            />
          </div>

          {/* Public Toggle */}
          <div className="flex items-center justify-between py-2">
            <div>
              <span className="text-sm font-medium">Show on website</span>
              <p className="text-xs text-gray-500">Help others find great boosters</p>
            </div>
            <div
              role="switch"
              aria-checked={formData.is_public}
              tabIndex={0}
              onClick={() => setFormData({ ...formData, is_public: !formData.is_public })}
              onKeyDown={(e) => {
                if (e.key === 'Enter' || e.key === ' ') {
                  e.preventDefault()
                  setFormData({ ...formData, is_public: !formData.is_public })
                }
              }}
              className={`relative w-12 h-6 rounded-full transition-colors duration-200 flex-shrink-0 cursor-pointer ${
                formData.is_public ? 'bg-wow-gold' : 'bg-gray-700'
              }`}
            >
              <span
                className="pointer-events-none absolute top-1 w-4 h-4 rounded-full bg-white shadow-md"
                style={{
                  transform: formData.is_public ? 'translateX(28px)' : 'translateX(4px)',
                  transition: 'transform 200ms ease-out'
                }}
              />
            </div>
          </div>

          {/* Submit */}
          <div className="flex gap-3 pt-2">
            <button
              type="button"
              onClick={handleClose}
              className="flex-1 py-3 rounded-xl border border-gray-700 text-gray-400 hover:bg-gray-800 transition-colors"
            >
              Maybe Later
            </button>
            <button
              type="submit"
              disabled={formData.rating === 0 || submitReview.isPending}
              className="flex-1 py-3 rounded-xl bg-gradient-to-r from-wow-gold to-yellow-600 text-black font-bold disabled:opacity-50 disabled:cursor-not-allowed hover:shadow-lg hover:shadow-wow-gold/30 transition-all duration-200"
            >
              {submitReview.isPending ? (
                <span className="flex items-center justify-center gap-2">
                  <svg className="animate-spin w-5 h-5" viewBox="0 0 24 24">
                    <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" fill="none" />
                    <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z" />
                  </svg>
                  Submitting...
                </span>
              ) : (
                'Submit Review'
              )}
            </button>
          </div>
        </form>
      </div>
    </Modal>
  )
}
