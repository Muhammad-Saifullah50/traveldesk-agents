import Link from "next/link";

export function SiteFooter() {
  return (
    <footer className="border-t border-white/10 bg-obsidian/60 backdrop-blur-md mt-auto">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-12">
        <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-8 pb-8 border-b border-white/10">
          <div className="sm:col-span-2">
            <div className="flex items-center gap-2 mb-3">
              <span className="font-serif text-xl font-semibold text-chalk">TravelDesk</span>
            </div>
            <p className="text-sm text-mist max-w-sm leading-relaxed">
              Grounded travel briefs, built like a private concierge. Calm, practical, geo-grouped itineraries backed by live search.
            </p>
            <div className="flex flex-wrap gap-2 mt-4">
              {["Powered by SerpAPI", "Tavily", "OpenRouter"].map((t) => (
                <span key={t} className="text-[11px] font-medium bg-white/5 border border-white/10 text-mist px-2.5 py-1 rounded-full">{t}</span>
              ))}
            </div>
          </div>
          <div>
            <p className="text-xs font-semibold uppercase tracking-wider text-chalk mb-3">Explore</p>
            <ul className="space-y-2 text-sm text-mist">
              <li><Link href="/" className="hover:text-chalk transition-colors">Home</Link></li>
              <li><Link href="/plan" className="hover:text-chalk transition-colors">Trip planner</Link></li>
              <li><Link href="/#pipeline" className="hover:text-chalk transition-colors">How your brief is built</Link></li>
            </ul>
          </div>
          <div>
            <p className="text-xs font-semibold uppercase tracking-wider text-chalk mb-3">Account</p>
            <ul className="space-y-2 text-sm text-mist">
              <li><Link href="/sign-in" className="hover:text-chalk transition-colors">Sign in</Link></li>
              <li><Link href="/sign-up" className="hover:text-chalk transition-colors">Get started</Link></li>
            </ul>
          </div>
        </div>
        <div className="pt-6 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-2 text-xs text-mist">
          <p>&copy; 2027 TravelDesk. All rights reserved.</p>
          <p>Prices and availability are indicative; confirm before booking.</p>
        </div>
      </div>
    </footer>
  );
}
