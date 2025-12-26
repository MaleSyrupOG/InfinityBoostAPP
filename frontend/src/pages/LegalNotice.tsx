export default function LegalNotice() {
  return (
    <div className="max-w-4xl mx-auto px-4 py-12">
      <h1 className="text-3xl font-bold text-wow-gold mb-2">Legal Notice</h1>
      <p className="text-gray-400 mb-8">Last updated: December 26, 2025</p>

      <div className="space-y-6 text-gray-300">
        <section>
          <h2 className="text-xl font-semibold text-white mb-3">Website Information</h2>
          <div className="space-y-2">
            <p><span className="text-gray-400">Website name:</span> Infinity Boost</p>
            <p><span className="text-gray-400">Contact email:</span> <a href="mailto:admin@infinityboost.me" className="text-wow-gold hover:underline">admin@infinityboost.me</a></p>
            <p><span className="text-gray-400">Website owner:</span> No registered fiscal address</p>
          </div>
        </section>

        <section>
          <h2 className="text-xl font-semibold text-white mb-3">Legal Framework</h2>
          <p>In accordance with Spain's Law 34/2002 on Information Society Services and Electronic Commerce (LSSI-CE), Infinity Boost provides a service to connect World of Warcraft players.</p>
        </section>

        <section>
          <h2 className="text-xl font-semibold text-white mb-3">Service Disclaimer</h2>
          <p>Users acknowledge and accept that Infinity Boost only facilitates contact between players and does not organize or manage any services.</p>
        </section>

        <section>
          <h2 className="text-xl font-semibold text-white mb-3">Governing Law and Jurisdiction</h2>
          <p>Spain</p>
        </section>
      </div>
    </div>
  )
}
