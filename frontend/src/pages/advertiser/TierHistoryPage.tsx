import { useQuery } from '@tanstack/react-query'
import PageTitle from '../../components/PageTitle'
import TierCard from '../../components/advertiser/TierCard'
import TierChanges from '../../components/customer/TierChanges'
import BlockTitle from '../../components/ui/BlockTitle'
import { advertiserApi } from '../../services/api'

const nameOf = (page: number) => ['advertiser-tier-history', page]

/** The tier of an advertiser, how far the next one is and how it has changed. */
export default function TierHistoryPage() {
  // The card asks for the same
  const { data: tier } = useQuery({ queryKey: ['advertiser-tier'], queryFn: () => advertiserApi.getTierProgress() })

  return (
    <div className="space-y-6">
      <PageTitle />

      <TierCard />

      <section aria-labelledby="tier-changes" className="card p-4 sm:p-6">
        <BlockTitle id="tier-changes">Tier Changes</BlockTitle>
        <TierChanges tiers={tier?.data.tier_benefits ?? []} name={nameOf} read={advertiserApi.getTierHistory} />
      </section>
    </div>
  )
}
