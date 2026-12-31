export const ROUTES = {
  // Public
  home: '/',
  services: '/services',
  lookup: '/lookup',
  /** The page of an order, for whoever is in it. */
  order: (number: string) => `/lookup?order=${number}`,
  joinTeam: '/join-team',
  /** With a choice made there. */
  joinAs: (choice: 'booster' | 'advertiser' | 'both') => `/join-team?as=${choice}`,
  /** The tab of Services, with the game whose bundles they are. */
  bundles: (gameId?: string | null) => `/services?category=bundles${gameId ? `&game=${gameId}` : ''}`,
  bundleDetail: (id: string) => `/bundle/${id}`,
  serviceDetail: (id: string) => `/service/${id}`,
  raids: '/raids',
  /** The tab of Services with the raids, which their runs are of. */
  raidsForSale: '/services?category=RAID',
  /** The runs of one raid. */
  raidRuns: (serviceId: string) => `/raids?raid=${serviceId}`,
  raidRun: (number: number) => `/raids/${number}`,
  boosterProfile: (id: string) => `/boosters/${id}`,
  affiliate: '/affiliate',
  disputes: '/disputes',
  settings: '/settings',
  /** My Orders of a customer. */
  dashboard: '/dashboard',
  authCallback: '/auth/callback',
  terms: '/terms',
  privacy: '/privacy',
  legal: '/legal',

  // Booster
  booster: '/booster',
  boosterQueue: '/booster/queue',
  boosterOrders: '/booster/orders',
  boosterEarnings: '/booster/earnings',
  boosterPerformance: '/booster/performance',
  boosterRaids: '/booster/raids',
  boosterRaidRun: (number: number) => `/booster/raids/${number}`,

  // Advertiser
  advertiser: '/advertiser',
  advertiserOrders: '/advertiser/orders',
  advertiserCreate: '/advertiser/create',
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
  /** The gold of the customers that is with their advertisers, or that goes back once it came from them. */
  adminHandOvers: '/admin/payments/advertiser#gold-with-advertisers',
  adminPaymentsTransactions: '/admin/payments/transactions',
  adminPaymentsReceivers: '/admin/payments/receivers',
  adminPaymentsRates: '/admin/payments/rates',
  adminPeopleUsers: '/admin/people/users',
  adminUser: (id: string) => `/admin/people/users?user=${id}`,
  adminPeopleApplications: '/admin/people/applications',
  adminPeopleReviews: '/admin/people/reviews',
  adminAnalyticsRevenue: '/admin/analytics/revenue',
  adminAnalyticsOperations: '/admin/analytics/operations',
  adminCatalogGames: '/admin/catalog/games',
  adminCatalogServices: '/admin/catalog/services',
  adminCatalogBundles: '/admin/catalog/bundles',
  adminSystemPartners: '/admin/system/partners',
  adminSystemAudit: '/admin/system/audit',
} as const;
