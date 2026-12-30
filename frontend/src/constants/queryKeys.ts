/**
 * Centralized React Query key constants.
 *
 * All query keys used across the frontend are defined here so that
 * cache invalidation, prefetching, and refetching can reference a
 * single source of truth. Keys are organised by domain.
 *
 * Usage:
 *   import { QUERY_KEYS } from '@/constants/queryKeys';
 *   useQuery({ queryKey: QUERY_KEYS.orders, ... });
 *   useQuery({ queryKey: QUERY_KEYS.order(id), ... });
 */

export const QUERY_KEYS = {
  // ---------------------------------------------------------------------------
  // Orders
  // ---------------------------------------------------------------------------
  orders: ['orders'] as const,
  ordersQueue: ['orders', 'queue'] as const,
  ordersAssigned: ['orders', 'assigned'] as const,
  myOrders: ['my-orders'] as const,
  adminOrders: ['admin-orders'] as const,
  rollingOrders: ['rolling-orders'] as const,
  boosterOrders: ['booster-orders'] as const,
  boosterOrdersInProgress: ['booster-orders', 'in_progress'] as const,
  boosterOrdersCompleted: ['booster-orders', 'completed'] as const,
  order: (id: string) => ['order', id] as const,
  orderDetail: (id: string) => ['order-detail', id] as const,
  orderHistory: (id: string) => ['order-history', id] as const,
  orderProgress: (id: string) => ['order-progress', id] as const,
  advertiserOrders: (status?: string) =>
    status
      ? (['advertiser-orders', status] as const)
      : (['advertiser-orders'] as const),

  // ---------------------------------------------------------------------------
  // Tracking
  // ---------------------------------------------------------------------------
  tracking: (id: string) => ['tracking', id] as const,
  eta: (id: string) => ['eta', id] as const,
  screenshots: (id: string) => ['screenshots', id] as const,
  rolls: (id: string) => ['rolls', id] as const,

  // ---------------------------------------------------------------------------
  // Booster Performance
  // ---------------------------------------------------------------------------
  boosterPerformance: ['booster-performance'] as const,
  boosterPerformanceTrends: (start: string, end: string, gran: string) =>
    ['booster-performance-trends', start, end, gran] as const,
  boosterPercentiles: ['booster-percentiles'] as const,
  boosterRecommended: ['booster-recommended'] as const,
  boosterEarnings: ['booster-earnings'] as const,

  // ---------------------------------------------------------------------------
  // Services & Products
  // ---------------------------------------------------------------------------
  games: ['games'] as const,
  categories: (gameId?: string) =>
    gameId ? (['categories', gameId] as const) : (['categories'] as const),
  services: (...args: string[]) => ['services', ...args] as const,
  raidRuns: (raidId?: string) =>
    raidId ? (['raid-runs', raidId] as const) : (['raid-runs'] as const),
  raidRun: (number: string) => ['raid-run', number] as const,
  raidSeat: (number: string) => ['raid-seat', number] as const,
  adminRaidRuns: (ended?: boolean) =>
    ended === undefined ? (['admin-raid-runs'] as const) : (['admin-raid-runs', ended] as const),
  raidRunForm: ['raid-run-form'] as const,
  boosterRaids: ['booster-raids'] as const,
  raidCrew: (number: string) => ['raid-crew', number] as const,
  bundles: (gameId?: string) =>
    gameId ? (['bundles', gameId] as const) : (['bundles'] as const),
  bundle: (id: string, region?: string) =>
    region ? (['bundle', id, region] as const) : (['bundle', id] as const),
  flashSales: ['flashSales'] as const,
  flashSalesHomepage: ['flashSales', 'homepage'] as const,
  flashSalesActive: ['flashSales', 'active'] as const,
  flashSale: (id: string, category?: string) =>
    category
      ? (['flashSale', id, category] as const)
      : (['flashSale', id] as const),
  seasonalEvents: ['seasonalEvents'] as const,

  // ---------------------------------------------------------------------------
  // Boosters / Profiles
  // ---------------------------------------------------------------------------
  boosters: ['boosters'] as const,
  booster: (id: string) => ['booster', id] as const,
  boosterReviews: (id: string, page?: number) =>
    page !== undefined
      ? (['booster-reviews', id, page] as const)
      : (['booster-reviews', id] as const),
  adminBoosters: ['admin-boosters'] as const,
  boosterRecommendations: (id: string) =>
    ['booster-recommendations', id] as const,

  // ---------------------------------------------------------------------------
  // Admin Dashboard
  // ---------------------------------------------------------------------------
  adminStats: ['admin-stats'] as const,
  adminPendingOrders: ['admin-pending-orders'] as const,
  adminApplications: (filter?: string) =>
    filter
      ? (['admin-applications', filter] as const)
      : (['admin-applications'] as const),
  adminApplicationStats: ['admin-application-stats'] as const,
  adminAdvertiserApplications: (filter?: string) =>
    filter
      ? (['admin-advertiser-applications', filter] as const)
      : (['admin-advertiser-applications'] as const),
  adminAdvertiserApplicationStats: [
    'admin-advertiser-application-stats',
  ] as const,
  adminUsers: ['admin-users'] as const,
  adminGames: ['admin-games'] as const,
  adminGamesList: ['admin-games-list'] as const,
  adminServices: ['admin-services'] as const,
  adminBundles: ['admin-bundles'] as const,
  adminFlashSales: ['admin-flash-sales'] as const,
  adminBoosterEarnings: ['admin-booster-earnings'] as const,
  adminAdvertiserEarnings: ['admin-advertiser-earnings'] as const,
  adminAdvertiserPayments: ['admin-advertiser-payments'] as const,
  adminBoosterPayments: ['admin-booster-payments'] as const,
  goldReceivers: ['gold-receivers'] as const,
  adminHandOvers: ['admin-hand-overs'] as const,
  adminSlaBreaches: ['admin-sla-breaches'] as const,
  adminReviews: ['admin-reviews'] as const,
  adminTransactions: ['admin-transactions'] as const,
  adminTransactionStats: ['admin-transaction-stats'] as const,

  // ---------------------------------------------------------------------------
  // Analytics
  // ---------------------------------------------------------------------------
  adminTrendCurrent: (days: number) => ['admin-trend-current', days] as const,
  adminTrendDouble: (days: number) => ['admin-trend-double', days] as const,
  analyticsRevenue: (days: number) => ['analytics-revenue', days] as const,
  analyticsServices: (days: number) => ['analytics-services', days] as const,
  analyticsPeakHours: (days: number) =>
    ['analytics-peak-hours', days] as const,
  analyticsRetention: (days: number) =>
    ['analytics-retention', days] as const,

  // ---------------------------------------------------------------------------
  // SLA & Operations
  // ---------------------------------------------------------------------------
  slaStats: (days: number) => ['sla-stats', days] as const,
  slaConfigs: ['sla-configs'] as const,
  slaBreaches: ['sla-breaches'] as const,
  disputes: (status?: string) =>
    status ? (['disputes', status] as const) : (['disputes'] as const),
  disputeStats: ['dispute-stats'] as const,
  shifts: ['shifts'] as const,
  autoAssignConfig: ['auto-assign-config'] as const,
  auditLogs: (action?: string, resourceType?: string) =>
    ['audit-logs', action, resourceType].filter(Boolean) as string[],
  auditActions: ['audit-actions'] as const,
  auditResourceTypes: ['audit-resource-types'] as const,

  // ---------------------------------------------------------------------------
  // Earnings & Payments
  // ---------------------------------------------------------------------------
  myPayments: ['my-payments'] as const,
  advertiserEarnings: ['advertiser-earnings'] as const,
  advertiserPayments: ['advertiser-payments'] as const,
  affiliateBalance: ['affiliate-balance'] as const,
  affiliateMe: ['affiliate', 'me'] as const,
  affiliate: ['affiliate'] as const,

  // ---------------------------------------------------------------------------
  // User Features
  // ---------------------------------------------------------------------------
  savedCharacters: ['saved-characters'] as const,
  favorites: ['favorites'] as const,
  notifications: ['notifications'] as const,
  notificationsUnreadCount: ['notifications-unread-count'] as const,
  hasReview: (orderId: string) => ['hasReview', orderId] as const,
  reviews: ['reviews'] as const,
  publicReviews: ['public-reviews'] as const,
  publicReviewsMarquee: ['public-reviews-marquee'] as const,

  // ---------------------------------------------------------------------------
  // Application Status
  // ---------------------------------------------------------------------------
  applicationStatus: (discordId: string) =>
    ['application-status', discordId] as const,
  advertiserApplicationStatus: (discordId: string) =>
    ['advertiser-application-status', discordId] as const,

  // ---------------------------------------------------------------------------
  // Webhooks
  // ---------------------------------------------------------------------------
  webhooks: ['webhooks'] as const,
  webhookEventTypes: ['webhook-event-types'] as const,
  webhookDeliveries: (webhookId: string) =>
    ['webhook-deliveries', webhookId] as const,

  // ---------------------------------------------------------------------------
  // Import
  // ---------------------------------------------------------------------------
  importTemplate: ['import-template'] as const,

  // ---------------------------------------------------------------------------
  // Customer Orders (legacy)
  // ---------------------------------------------------------------------------
  customerOrders: ['customer-orders'] as const,

  // ---------------------------------------------------------------------------
  // Customer Loyalty Tiers
  // ---------------------------------------------------------------------------
  customerTier: ['customer-tier'] as const,
  customerTierHistory: (page?: number) =>
    page !== undefined
      ? (['customer-tier-history', page] as const)
      : (['customer-tier-history'] as const),
  referral: ['referral'] as const,

  // ---------------------------------------------------------------------------
  // Rates & Rewards
  // ---------------------------------------------------------------------------
  adminAdvertiserTiers: ['admin-advertiser-tiers'] as const,
  adminLoyaltyTiers: ['admin-loyalty-tiers'] as const,
  adminMilestones: ['admin-milestones'] as const,
  adminReferralReward: ['admin-referral-reward'] as const,
} as const;
