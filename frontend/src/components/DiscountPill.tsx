/** What is taken off a price, by a sale or by a bundle, in the list and on the page of each one. */
export default function DiscountPill({ isBig = false, children }: { isBig?: boolean; children: string }) {
  return (
    <span className={`inline-block whitespace-nowrap rounded-full bg-red-600 font-bold text-white ${isBig ? 'px-3 py-1 text-sm' : 'px-2 py-1 text-xs'}`}>
      {children}
    </span>
  )
}
