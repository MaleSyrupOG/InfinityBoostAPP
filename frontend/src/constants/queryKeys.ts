/** The names of the queries that more than one place reads or asks for again. The others are written where they are used. */
export const QUERY_KEYS = {
  // Raid runs
  raidRuns: (raidId?: string) =>
    raidId ? (['raid-runs', raidId] as const) : (['raid-runs'] as const),
  raidRun: (number: string) => ['raid-run', number] as const,
  raidSeat: (number: string) => ['raid-seat', number] as const,
  adminRaidRuns: (ended?: boolean) =>
    ended === undefined ? (['admin-raid-runs'] as const) : (['admin-raid-runs', ended] as const),
  raidRunForm: ['raid-run-form'] as const,
  boosterRaids: ['booster-raids'] as const,
  raidCrew: (number: string) => ['raid-crew', number] as const,

  // Gold
  adminAdvertiserPaymentsOpen: ['admin-advertiser-payments', 'open'] as const,
  goldReceivers: ['gold-receivers'] as const,
  adminHandOvers: ['admin-hand-overs'] as const,
  /** Who waits for gold that nobody has sent, and the payouts that are open: Command Center, the menu and the pages of the payouts. */
  owed: ['admin-owed'] as const,
  /** Under the transactions: whatever changes them changes who waits for a refund. */
  adminRefunds: ['admin-transactions', 'refunds'] as const,

  // Disputes and boosters
  disputes: (status?: string) =>
    status ? (['disputes', status] as const) : (['disputes'] as const),
  disputeStats: ['dispute-stats'] as const,
  /** How the boosters are ranked, and who would be first for an order of this kind. */
  boosterRanking: (category: string) => ['booster-ranking', category] as const,

  // Applications
  adminAdvertiserApplicationStats: ['admin-advertiser-application-stats'] as const,
  myApplications: ['my-applications'] as const,

  // Rates and rewards
  adminAdvertiserTiers: ['admin-advertiser-tiers'] as const,
  adminLoyaltyTiers: ['admin-loyalty-tiers'] as const,
  adminMilestones: ['admin-milestones'] as const,
  adminReferralReward: ['admin-referral-reward'] as const,
  customerTier: ['customer-tier'] as const,
  customerTierHistory: (page?: number) =>
    page !== undefined
      ? (['customer-tier-history', page] as const)
      : (['customer-tier-history'] as const),
  referral: ['referral'] as const,
} as const;
