// Barrel re-export file: preserves all existing import paths (from '../services/api')
// Domain modules live in ./api/ directory

// Shared axios client
export { api, API_URL } from './api/client'

// Auth
export { authApi } from './api/auth'
export type { User } from './api/auth'

// Games
export { gamesApi } from './api/games'
export type { Game, CreateGameData } from './api/games'

// Services & Categories
export {
  servicesApi, categoriesApi, categoryName, categoryOptions, WORK_CATEGORIES, SPECIALTIES, ABOUT_SPECIALTIES, NO_SPECIALTIES,
} from './api/services'
export type { Service, ServiceOption, ChoiceItem, ServicePrice, GameBrief, Category, CreateServiceData } from './api/services'

// Raid runs
export { crewApi, raidsApi, seatsApi } from './api/raids'
export type {
  AdminRun, ClosingSeat, CrewMember, LeaderData, LinkedCharacter, MySignup, RaidPrice, RaidPriceData, RaidPriceKind, RaidRun, RunClosing, RunCrew, RunCustomer, RunData,
  RunForBooster, RunFormData, SeatChoice, SeatData, SeatForAdmins, SeatOfOrder, SeatPage, SeatPrice, SeatReturns, SignupData, TableRow,
} from './api/raids'

// Orders
export { ordersApi } from './api/orders'
export type { Order, PayTo, CollectedBy, HandOver, HandOverState, HandOverSummary, OrderBooster, OrderRoll, RollResult, QueueOrder, AssignedOrder, CreateOrderData, UpdateOrderData, TransitionType, ActorType, OrderTransitionHistory, EarningsEntry, BoosterEarnings, BoosterPerformance, RecentCompletion, PerformanceTrendPoint, PeriodComparison, PerformanceTrendsResponse, BoosterPercentiles, RecommendedOrder } from './api/orders'

// Admin
export { adminApi } from './api/admin'
export type { CameWith, CreateTransactionData, OrderPayment, AdminReview, AdminReviewStats, AdminCreateOrderData, AdminOrderResponse, AdvertiserTier, LoyaltyTier, MilestoneConfig, MilestoneConfigUpdate, ReferralReward, GoldReceiver, GoldReceivers, HandOverDecision, HandOverRow } from './api/admin'

// Customer
export { customerApi } from './api/customer'
export type {
  SavedCharacter,
  CreateCharacterData,
  UpdateCharacterData,
  Review,
  CreateReviewData,
  UpdateReviewData,
  ReferralInfo,
  OrderProgress,
  BoosterBadge,
  BoosterProfile,
  BoosterReviewsResponse,
  CustomerStats,
  CustomerTierProgress,
  CustomerTierBenefit,
  CustomerTierHistoryItem,
  CustomerTierHistoryPage,
  MilestoneAchievement,
  MilestoneProgress,
  CustomerMilestonesResponse,
} from './api/customer'

// Notifications
export { notificationsApi } from './api/notifications'
export type { Notification } from './api/notifications'

// The addon of the game
export { addonApi } from './api/addon'
export type { Arrived, ArrivedAnswer, ArrivedMail, Giver, GoldList, SentAnswer, TickedMail } from './api/addon'

// Payments
export { boosterPaymentsApi, advertiserPaymentsApi } from './api/payments'
export type { AdvertiserPayment, PayoutQueueItem, BulkInitiateResult, AdvertiserBulkInitiateResult } from './api/payments'

// Applications
export { boosterApplicationsApi, advertiserApplicationsApi } from './api/applications'
export type {
  BoosterApplication,
  CreateBoosterApplication,
  BoosterApplicationStatusCheck,
  BoosterApplicationReview,
  BoosterApplicationStats,
  AdvertiserApplication,
  CreateAdvertiserApplication,
  AdvertiserApplicationStatusCheck,
  AdvertiserApplicationReview,
  AdvertiserApplicationStats,
} from './api/applications'

// Marketing
export { marketingApi } from './api/marketing'
export type {
  BundleItem,
  Bundle,
  FlashSale,
  AffiliateTier,
  AffiliateProfile,
  AffiliateEarning,
  AffiliateReferral,
  EventSpecialService,
  EventReward,
  SeasonalEvent,
} from './api/marketing'

// Analytics
export { analyticsApi } from './api/analytics'
export type {
  AnalyticsSummary,
  OrderVolumeAnalytics,
  RevenueAnalytics,
  ServicePopularity,
  PeakHoursAnalysis,
  CustomerRetention,
} from './api/analytics'

// Operations
export { operationsApi } from './api/operations'
export type {
  BoosterShift,
  Dispute,
  DisputeEvidenceFile,
  DisputeStats,
  ServiceCapacity,
  SLAConfig,
  SLABreach,
  SLAStats,
  SLAActiveOrder,
  SLAActiveResponse,
  BoosterRecommendation,
  BoosterRecommendationsResponse,
} from './api/operations'

// Customer Experience
export { customerExperienceApi } from './api/customer-experience'
export type {
  OrderFavorite,
  CreateFavoriteData,
  LiveTracking,
  OrderETA,
  OrderScreenshot,
} from './api/customer-experience'

// Advertiser
export { advertiserApi } from './api/advertiser'
export type {
  AdvertiserOrder,
  AdvertiserEarnings,
  CreateAdvertiserOrderData,
  CommissionEntry,
  PipelineSection,
  CommissionPipelineResponse,
  TierBenefitInfo,
  TierProgressResponse,
  TierHistoryItem,
  TierHistoryPage,
} from './api/advertiser'
