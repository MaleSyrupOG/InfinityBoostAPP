export const ROUTES = {
  // Public
  home: '/',
  services: '/services',
  lookup: '/lookup',
  /** The page of an order, for whoever is in it. */
  order: (number: string) => `/lookup?order=${number}`,
  joinTeam: '/join-team',
  becomeAdvertiser: '/become-advertiser',
  bundles: '/bundles',
  bundleDetail: (id: string) => `/bundle/${id}`,
  serviceDetail: (id: string) => `/service/${id}`,
  raids: '/raids',
  /** The runs of one raid. */
  raidRuns: (serviceId: string) => `/raids?raid=${serviceId}`,
  raidRun: (number: number) => `/raids/${number}`,
  boosterProfile: (id: string) => `/boosters/${id}`,
  affiliate: '/affiliate',
  disputes: '/disputes',
  settings: '/settings',
  dashboard: '/dashboard',
  authCallback: '/auth/callback',
  terms: '/terms',
  privacy: '/privacy',
  legal: '/legal',

  // Booster
  booster: '/booster',
  boosterQueue: '/booster/queue',
  boosterRolling: '/booster/rolling',
  boosterAssigned: '/booster/assigned',
  boosterOrders: '/booster/orders',
  boosterEarnings: '/booster/earnings',
  boosterPerformance: '/booster/performance',
  boosterRaids: '/booster/raids',
  boosterRaidRun: (number: number) => `/booster/raids/${number}`,

  // Advertiser
  advertiser: '/advertiser',
  advertiserOrders: '/advertiser/orders',
  advertiserCreate: '/advertiser/create',
  advertiserCommissions: '/advertiser/commissions',
  advertiserTier: '/advertiser/tier/history',
  advertiserEarnings: '/advertiser/earnings',

  // Admin
  admin: '/admin',
  adminOrders: '/admin/orders',
  adminOrderDetail: (id: string) => `/admin/orders/${id}`,
  adminOrdersImport: '/admin/orders/import',
  adminDisputes: '/admin/orders/disputes',
  /** Where one is settled. */
  adminDispute: (id: string) => `/admin/orders/disputes?dispute=${id}`,
  adminRaids: '/admin/raids',
  adminRaidRun: (number: number) => `/admin/raids/${number}`,
  adminPaymentsBooster: '/admin/payments/booster',
  adminPaymentsAdvertiser: '/admin/payments/advertiser',
  adminPaymentsTransactions: '/admin/payments/transactions',
  adminPaymentsReceivers: '/admin/payments/receivers',
  adminPaymentsRates: '/admin/payments/rates',
  adminPeopleUsers: '/admin/people/users',
  adminPeopleApplications: '/admin/people/applications',
  adminPeopleReviews: '/admin/people/reviews',
  adminAnalyticsRevenue: '/admin/analytics/revenue',
  adminAnalyticsOperations: '/admin/analytics/operations',
  adminCatalogGames: '/admin/catalog/games',
  adminCatalogServices: '/admin/catalog/services',
  adminCatalogBundles: '/admin/catalog/bundles',
  adminSystemPartners: '/admin/system/partners',
  adminSystemAudit: '/admin/system/audit',

  // Customer
  customerTierHistory: '/dashboard/tier/history',
} as const;
