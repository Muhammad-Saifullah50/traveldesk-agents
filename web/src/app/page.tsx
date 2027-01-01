"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { AccountControls } from "@/components/AccountControls";
import { SiteFooter } from "@/components/SiteFooter";

const QUICK_PROMPTS = [
  "5-day Kyoto food & temple escape from London, mid-range budget, Oct 14–19",
  "Long weekend in Lisbon from Dublin, boutique stay, walkable food & tiles, Nov 6–9",
  "Amalfi Coast for two from New York, 6 days, scenic ferry routes & coastal dining",
];

const QUICK_LABELS = ["Kyoto escape", "Weekend in Lisbon", "Amalfi for two"];

export default function Home() {
  const router = useRouter();
  const [quick, setQuick] = useState("");

  function goToPlanner(value?: string) {
    const q = (value ?? quick).trim();
    if (q) {
      router.push(`/plan?q=${encodeURIComponent(q)}`);
    } else {
      router.push("/plan");
    }
  }

  return (
    <main className="min-h-screen flex flex-col">
      <header className="sticky top-0 z-50 bg-obsidian/75 backdrop-blur-xl border-b border-white/10">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between gap-4">
          <Link href="/" className="flex items-center gap-2.5 text-left rounded-lg p-1 -ml-1 group focus-ring">
            <span className="w-9 h-9 rounded-full bg-white/10 border border-white/15 text-chalk flex items-center justify-center group-hover:bg-copper group-hover:border-copper transition-colors">
              <svg className="w-5 h-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <circle cx="12" cy="12" r="10" />
                <polygon points="16.24 7.76 14.12 14.12 7.76 16.24 9.88 9.88 16.24 7.76" />
              </svg>
            </span>
            <div>
              <span className="font-serif text-xl font-semibold tracking-tight text-chalk block leading-none">TravelDesk</span>
              <span className="text-[11px] uppercase tracking-widest text-mist font-medium hidden sm:block mt-0.5">Private AI Concierge</span>
            </div>
          </Link>

          <nav className="hidden md:flex items-center gap-7 text-sm font-medium text-mist">
            <a href="#how-it-works" className="hover:text-chalk transition-colors">How it works</a>
            <a href="#pipeline" className="hover:text-chalk transition-colors">Pipeline</a>
            <a href="#features" className="hover:text-chalk transition-colors">Features</a>
            <a href="#budget-styles" className="hover:text-chalk transition-colors">Budget styles</a>
            <a href="#stories" className="hover:text-chalk transition-colors">Stories</a>
          </nav>

          <AccountControls />
        </div>
      </header>

      {/* HERO */}
      <div className="border-b border-white/10">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 pt-12 pb-16 lg:pt-20 lg:pb-24">
          <div className="grid lg:grid-cols-12 gap-8 lg:gap-10 items-center">
            <div className="lg:col-span-6 space-y-7 animate-fade-up">
              <div className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-full bg-seaglass/15 border border-seaglass/30 text-seaglass text-xs font-semibold tracking-wide">
                <span className="w-1.5 h-1.5 rounded-full bg-seaglass"></span>
                Live Search &bull; Geo-Grouped Itineraries
              </div>

              <h1 className="font-serif text-4xl sm:text-5xl lg:text-[3.6rem] leading-[1.08] font-semibold tracking-tight text-chalk">
                Grounded travel briefs, built like a{" "}
                <span className="italic font-normal text-copper">private concierge</span>
              </h1>

              <p className="text-base sm:text-lg text-mist leading-relaxed max-w-xl">
                Describe your trip in plain English. TravelDesk parses your preferences, searches flights, stays, and local logistics concurrently, and crafts a calm, day-by-day Markdown brief.
              </p>

              <div className="flex flex-wrap items-center gap-3.5">
                <Link href="/plan" className="btn-copper focus-ring">
                  Plan my trip
                  <svg className="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                    <path d="M5 12h14" /><path d="m12 5 7 7-7 7" />
                  </svg>
                </Link>
                <a href="#how-it-works" className="px-5 py-3 rounded-full liquid-glass hover:bg-white/10 text-chalk font-medium text-sm transition-colors focus-ring">
                  See how it works
                </a>
              </div>

              <div className="liquid-glass rounded-2xl p-4 sm:p-5">
                <div className="flex items-center justify-between mb-2.5 gap-3">
                  <label htmlFor="quick-start-input" className="text-xs font-semibold uppercase tracking-wider text-mist">Quick-start a trip brief</label>
                  <span className="text-[11px] text-seaglass font-medium">Prefills planner &rarr;</span>
                </div>
                <textarea
                  id="quick-start-input"
                  rows={2}
                  value={quick}
                  onChange={(e) => setQuick(e.target.value)}
                  placeholder="e.g., 5 days in Kyoto from London in late October, mid-range budget, love quiet temples and ramen..."
                  className="w-full rounded-xl glass-input px-3.5 py-2.5 text-sm resize-none"
                />
                <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap gap-1.5">
                    {QUICK_PROMPTS.map((p, i) => (
                      <button key={p} type="button" onClick={() => setQuick(p)} className="text-xs bg-white/5 hover:bg-seaglass/20 border border-white/10 text-chalk/90 px-2.5 py-1 rounded-full transition-colors focus-ring">
                        {QUICK_LABELS[i]}
                      </button>
                    ))}
                  </div>
                  <button type="button" onClick={() => goToPlanner()} className="bg-white/12 hover:bg-white/20 border border-white/15 text-chalk text-xs font-semibold px-4 py-2 rounded-full transition-colors focus-ring">
                    Continue to planner
                  </button>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-x-6 gap-y-2 pt-1 text-xs text-mist">
                {["Grounded with live search", "Day-by-day geo-grouped brief", "Budget & interest aligned"].map((t) => (
                  <span key={t} className="flex items-center gap-1.5">
                    <svg className="w-4 h-4 text-seaglass" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true"><path d="M20 6 9 17l-5-5" /></svg>
                    {t}
                  </span>
                ))}
              </div>
            </div>

            <div className="lg:col-span-6 grid grid-cols-12 gap-4">
              <div className="col-span-12 relative rounded-3xl overflow-hidden border border-white/10 shadow-2xl h-[340px] sm:h-[380px]">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src="https://images.unsplash.com/photo-1493976040374-85c8e12f0c0e?auto=format&fit=crop&w=1200&q=85" alt="Kyoto streetscape at dusk" className="w-full h-full object-cover" />
                <div className="absolute inset-0 bg-gradient-to-t from-obsidian via-obsidian/35 to-transparent"></div>
                <div className="absolute left-5 right-5 bottom-5 flex items-end justify-between gap-4">
                  <div>
                    <p className="text-[11px] font-semibold uppercase tracking-widest text-copper">Sample Travel Brief</p>
                    <h3 className="font-serif text-2xl sm:text-3xl font-semibold text-chalk">Autumn in Kyoto</h3>
                  </div>
                  <span className="px-3 py-1 rounded-full bg-white/10 backdrop-blur-md border border-white/15 text-chalk text-xs font-semibold">Mid-range &bull; 5 Days</span>
                </div>
              </div>
              <div className="col-span-12 sm:col-span-7 liquid-glass rounded-2xl p-4 glass-hover">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-seaglass mb-1">Day 1 &bull; Higashiyama</p>
                <p className="text-xs text-mist leading-relaxed">Arrive via Haruka Express. Early walk through Ninenzaka &amp; Kiyomizu-dera. Dinner near Pontocho Alley.</p>
              </div>
              <div className="col-span-12 sm:col-span-5 liquid-glass rounded-2xl p-4 glass-hover">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-mist mb-2">Research Status</p>
                <div className="flex flex-wrap gap-1.5">
                  {["Flights", "Hotels", "Weather"].map((s) => (
                    <span key={s} className="px-2 py-0.5 rounded-full bg-seaglass/15 border border-seaglass/30 text-seaglass text-[11px] font-medium">{s}</span>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* HOW IT WORKS */}
      <div id="how-it-works" className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-20 lg:py-24">
        <div className="max-w-2xl mb-12">
          <p className="text-xs font-semibold uppercase tracking-widest text-copper mb-2">How it works</p>
          <h2 className="font-serif text-3xl sm:text-4xl font-semibold text-chalk tracking-tight">From a single sentence to a ready-to-follow itinerary</h2>
          <p className="text-mist mt-3 leading-relaxed">No endless browser tabs or fragmented spreadsheets. TravelDesk orchestrates the research and hands you a cohesive brief.</p>
        </div>
        <div className="grid md:grid-cols-3 gap-5">
          {[
            { n: "01", title: "Share your trip idea", body: "Write your destination, origin, rough or exact dates, budget style, and what you love—food, quiet neighborhoods, architecture, or pace." },
            { n: "02", title: "Research & plan concurrently", body: "We query flights and hotels via SerpAPI while researching attractions, seasonal weather, and local transit via Tavily—simultaneously." },
            { n: "03", title: "Get a practical day-by-day brief", body: "Receive a clean, geographically grouped Markdown travel brief with source notes, research status, and transparent usage details." },
          ].map((s) => (
            <article key={s.n} className="liquid-glass rounded-2xl p-7 glass-hover">
              <div className="w-11 h-11 rounded-xl bg-seaglass/15 border border-seaglass/30 text-seaglass flex items-center justify-center font-serif text-lg font-semibold mb-5">{s.n}</div>
              <h3 className="font-serif text-xl font-semibold text-chalk mb-2">{s.title}</h3>
              <p className="text-sm text-mist leading-relaxed">{s.body}</p>
            </article>
          ))}
        </div>
      </div>

      {/* PIPELINE */}
      <div id="pipeline" className="bg-charcoal/50 border-y border-white/10 py-20 lg:py-24">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="grid lg:grid-cols-12 gap-12 items-start">
            <div className="lg:col-span-5 lg:sticky lg:top-24 space-y-6">
              <div>
                <p className="text-xs font-semibold uppercase tracking-widest text-copper mb-2">How your brief is built</p>
                <h2 className="font-serif text-3xl sm:text-4xl font-semibold text-chalk tracking-tight">A transparent 7-step research pipeline</h2>
                <p className="text-mist mt-3 text-sm sm:text-base leading-relaxed">Every itinerary is assembled in the open. Watch each stage execute in real time and see what came from live search versus planning synthesis.</p>
              </div>
              <div className="liquid-glass rounded-2xl p-5 space-y-4">
                <p className="text-xs font-semibold uppercase tracking-wider text-mist">Powered by trusted providers</p>
                <div className="space-y-3 text-xs text-mist leading-relaxed">
                  <div className="flex items-start gap-3"><span className="px-2 py-0.5 rounded-full bg-seaglass/15 border border-seaglass/30 text-seaglass text-[11px] font-semibold mt-0.5 shrink-0">SerpAPI</span><p><strong className="text-chalk">Live flights &amp; hotels:</strong> Grounds route options, airline context, and neighborhood stays.</p></div>
                  <div className="flex items-start gap-3"><span className="px-2 py-0.5 rounded-full bg-seaglass/15 border border-seaglass/30 text-seaglass text-[11px] font-semibold mt-0.5 shrink-0">Tavily</span><p><strong className="text-chalk">Attractions &amp; logistics:</strong> Fetches opening windows, transit notes, and weather context.</p></div>
                  <div className="flex items-start gap-3"><span className="px-2 py-0.5 rounded-full bg-white/10 border border-white/15 text-chalk text-[11px] font-semibold mt-0.5 shrink-0">OpenRouter</span><p><strong className="text-chalk">Structured synthesis:</strong> Orchestrates parsing, geo-grouping, and polished brief writing.</p></div>
                </div>
              </div>
              <div className="rounded-2xl border border-seaglass/25 bg-seaglass/10 p-4 text-xs text-chalk/90 leading-relaxed">
                <strong className="font-semibold block mb-1 text-seaglass">Data freshness &amp; transparency</strong>
                Prices and availability are indicative and refreshed at plan time. Provider-sourced facts are separated from editorial estimates—always confirm before booking.
              </div>
            </div>
            <div className="lg:col-span-7 relative pl-8 sm:pl-10 space-y-4">
              <div className="absolute left-3.5 sm:left-4 top-3 bottom-3 w-px bg-white/10"></div>
              {[
                { n: "1", title: "Parse your request", meta: "TripSpec", body: "Extracts origin, destination, travel dates, budget tier, interests, and a tailored search plan." },
                { n: "2", title: "Concurrent live searches", body: "Runs independent queries in parallel: flights and hotels via SerpAPI, attractions, logistics, and weather via Tavily." },
                { n: "3", title: "Merge & filter results", body: "Removes duplicates, flags missing or partial search responses, and prioritizes matches for your budget style." },
                { n: "4", title: "Geo-grouped itinerary generation", body: "Clusters sights and dining by neighborhood so your days flow naturally without exhausting zig-zagging." },
                { n: "5", title: "Markdown brief synthesis", body: "Transforms the plan into a readable editorial travel document with tables, day headers, and practical notes." },
                { n: "6", title: "Quality & consistency review", body: "Checks pacing, date alignment, and gaps—surfacing honest research status badges when a source returns no results." },
                { n: "7", title: "Delivery to your workspace", body: "Saves the brief to your account history with complete usage transparency so you can revisit it anytime.", last: true },
              ].map((s) => (
                <div key={s.n} className={`relative liquid-glass rounded-2xl p-5 glass-hover ${s.last ? "border-copper/40" : ""}`}>
                  <span className={`absolute -left-8 sm:-left-10 top-5 w-7 h-7 rounded-full text-xs font-semibold flex items-center justify-center ${s.last ? "bg-copper text-white" : "bg-charcoal border border-white/20 text-chalk"}`}>{s.n}</span>
                  <div className="flex items-center justify-between gap-2 mb-1">
                    <h3 className="font-serif text-lg font-semibold text-chalk">{s.title}</h3>
                    {s.meta ? <span className="text-[11px] font-mono bg-white/5 border border-white/10 text-mist px-2 py-0.5 rounded">{s.meta}</span> : null}
                  </div>
                  <p className="text-sm text-mist">{s.body}</p>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>

      {/* FEATURES */}
      <div id="features" className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-20 lg:py-24">
        <div className="max-w-2xl mb-12">
          <p className="text-xs font-semibold uppercase tracking-widest text-copper mb-2">What you get</p>
          <h2 className="font-serif text-3xl sm:text-4xl font-semibold text-chalk tracking-tight">Thoughtful details that make planning feel calm</h2>
        </div>
        <div className="grid md:grid-cols-12 gap-5">
          <div className="md:col-span-7 liquid-glass rounded-2xl p-7 glass-hover">
            <span className="text-xs font-semibold uppercase tracking-wider text-seaglass">Spatial Routing</span>
            <h3 className="font-serif text-2xl font-semibold text-chalk mt-2 mb-2">Geo-grouped days</h3>
            <p className="text-sm text-mist leading-relaxed max-w-lg">Neighborhood-first routing keeps daily transit light and leaves breathing room to wander between cafes, sights, and viewpoints.</p>
          </div>
          <div className="md:col-span-5 liquid-glass rounded-2xl p-7 glass-hover">
            <span className="text-xs font-semibold uppercase tracking-wider text-copper">Live Grounding</span>
            <h3 className="font-serif text-2xl font-semibold text-chalk mt-2 mb-2">Flights &amp; hotel data</h3>
            <p className="text-sm text-mist leading-relaxed">Real-time search snapshots grounded by SerpAPI whenever dates are provided.</p>
          </div>
          {[
            { t: "Budget-aligned picks", b: "Stays, dining, and transport tailored to Budget, Mid-range, or Luxury tiers." },
            { t: "Weather & logistics", b: "Airport transfers, seasonal packing hints, and transit passes summarized clearly." },
            { t: "Interest personalization", b: "Weighted around what matters to you: food markets, museums, hiking, or slow mornings." },
            { t: "Transparent search notes", b: "Surfaces what was found, skipped, or unavailable—no silent guessing." },
            { t: "Saved trip history", b: "Reopen past briefs in one click inside your planner workspace." },
            { t: "Usage transparency", b: "See LLM calls, token counts, and cost breakdowns on every completed job." },
          ].map((f) => (
            <div key={f.t} className="md:col-span-4 liquid-glass rounded-2xl p-6 glass-hover">
              <h3 className="font-serif text-lg font-semibold text-chalk mb-2">{f.t}</h3>
              <p className="text-sm text-mist leading-relaxed">{f.b}</p>
            </div>
          ))}
        </div>
      </div>

      {/* BUDGET STYLES */}
      <div id="budget-styles" className="bg-charcoal/50 border-y border-white/10 py-20 lg:py-24">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="text-center max-w-2xl mx-auto mb-14">
            <p className="text-xs font-semibold uppercase tracking-widest text-copper mb-2">Budget styles</p>
            <h2 className="font-serif text-3xl sm:text-4xl font-semibold text-chalk tracking-tight">Plans tailored to how you like to travel</h2>
            <p className="text-mist mt-3">Choose a travel style—TravelDesk adjusts stays, dining, transport, and daily pace accordingly.</p>
          </div>
          <div className="grid md:grid-cols-3 gap-6 items-stretch">
            <div className="liquid-glass rounded-3xl p-8 flex flex-col glass-hover">
              <p className="text-xs font-semibold uppercase tracking-widest text-mist mb-2">Tier 01</p>
              <h3 className="font-serif text-2xl font-semibold text-chalk mb-2">Budget</h3>
              <p className="text-sm text-mist mb-6">Smart value, local flavor, and efficient transit.</p>
              <ul className="space-y-3 text-sm text-mist flex-1 mb-8">
                <li><strong className="text-chalk">Flights:</strong> Economy &amp; flexible routes</li>
                <li><strong className="text-chalk">Stays:</strong> Clean guesthouses, hostels, well-connected 2–3★ hotels</li>
                <li><strong className="text-chalk">Food:</strong> Street food, neighborhood cafés &amp; markets</li>
                <li><strong className="text-chalk">Pace:</strong> Public transit &amp; high-value free sights</li>
              </ul>
              <button onClick={() => goToPlanner("Budget-friendly 4 days in Lisbon from London, local eateries and walkable neighborhoods")} className="w-full py-3 rounded-full border border-white/15 hover:bg-white/10 text-chalk text-sm font-semibold transition-colors focus-ring">Plan a Budget trip</button>
            </div>
            <div className="liquid-glass-strong border-copper/50 rounded-3xl p-8 flex flex-col relative">
              <span className="absolute -top-3 left-1/2 -translate-x-1/2 px-3.5 py-1 rounded-full bg-copper text-white text-[11px] font-semibold tracking-wide shadow-lg shadow-copper/25">Recommended</span>
              <p className="text-xs font-semibold uppercase tracking-widest text-seaglass mb-2">Tier 02</p>
              <h3 className="font-serif text-2xl font-semibold text-chalk mb-2">Mid-range</h3>
              <p className="text-sm text-mist mb-6">Balanced comfort, boutique character, and unhurried days.</p>
              <ul className="space-y-3 text-sm text-chalk/85 flex-1 mb-8">
                <li><strong className="text-chalk">Flights:</strong> Direct or convenient one-stop economy</li>
                <li><strong className="text-chalk">Stays:</strong> Design-forward boutique &amp; central 3–4★ hotels</li>
                <li><strong className="text-chalk">Food:</strong> Beloved local bistros, bakeries &amp; a splurge dinner</li>
                <li><strong className="text-chalk">Pace:</strong> Comfortable mix of walking, transit &amp; occasional taxis</li>
              </ul>
              <button onClick={() => goToPlanner("5-day Kyoto food & temple escape from London, mid-range boutique stay, Oct 14–19")} className="w-full py-3 rounded-full bg-copper hover:bg-copperdark text-white text-sm font-semibold transition-colors shadow-lg shadow-copper/20 focus-ring">Plan a Mid-range trip</button>
            </div>
            <div className="liquid-glass rounded-3xl p-8 flex flex-col glass-hover">
              <p className="text-xs font-semibold uppercase tracking-widest text-mist mb-2">Tier 03</p>
              <h3 className="font-serif text-2xl font-semibold text-chalk mb-2">Luxury</h3>
              <p className="text-sm text-mist mb-6">Elevated stays, seamless logistics, and curated dining.</p>
              <ul className="space-y-3 text-sm text-mist flex-1 mb-8">
                <li><strong className="text-chalk">Flights:</strong> Premium economy or business class context</li>
                <li><strong className="text-chalk">Stays:</strong> Five-star properties, ryokans &amp; heritage hotels</li>
                <li><strong className="text-chalk">Food:</strong> Tasting menus, wine bars &amp; reservation-worthy spots</li>
                <li><strong className="text-chalk">Pace:</strong> Private transfers &amp; deeply relaxed scheduling</li>
              </ul>
              <button onClick={() => goToPlanner("Luxury 6 days on the Amalfi Coast from New York, coastal villa stay & private boat day")} className="w-full py-3 rounded-full border border-white/15 hover:bg-white/10 text-chalk text-sm font-semibold transition-colors focus-ring">Plan a Luxury trip</button>
            </div>
          </div>
        </div>
      </div>

      {/* TESTIMONIALS */}
      <div id="stories" className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-20 lg:py-24">
        <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4 mb-12">
          <div>
            <p className="text-xs font-semibold uppercase tracking-widest text-copper mb-2">Traveler stories</p>
            <h2 className="font-serif text-3xl sm:text-4xl font-semibold text-chalk tracking-tight">Calm trips start with a clear plan</h2>
          </div>
          <span className="text-xs text-mist liquid-glass px-3 py-1 rounded-full self-start sm:self-auto">Sample stories</span>
        </div>
        <div className="grid md:grid-cols-3 gap-6">
          {[
            { quote: "Grouping Kyoto by Higashiyama, Arashiyama, and Central saved us hours on buses. It felt like reading a thoughtful magazine guide made just for our dates.", name: "Hannah R.", trip: "Autumn escape · Kyoto, Japan" },
            { quote: "I loved seeing the research status right next to the itinerary. Knowing which parts were live-searched versus suggested gave me total confidence before booking.", name: "David K.", trip: "Long weekend · Lisbon, Portugal" },
            { quote: "The clarification questions caught that we wanted scenic drives instead of long hikes in the Highlands. Everything felt wonderfully paced.", name: "Priya M.", trip: "Road trip · Scottish Highlands" },
          ].map((t) => (
            <figure key={t.name} className="liquid-glass rounded-2xl p-7 flex flex-col justify-between glass-hover">
              <div>
                <div className="text-copper text-sm mb-3" aria-label="5 out of 5 stars">&#9733;&#9733;&#9733;&#9733;&#9733;</div>
                <blockquote className="text-sm text-chalk/90 leading-relaxed mb-6">&ldquo;{t.quote}&rdquo;</blockquote>
              </div>
              <figcaption className="text-xs text-mist border-t border-white/10 pt-4">
                <strong className="text-chalk block text-sm">{t.name}</strong>
                {t.trip}
              </figcaption>
            </figure>
          ))}
        </div>
      </div>

      {/* FINAL CTA */}
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 pb-20 w-full">
        <div className="liquid-glass-strong rounded-3xl px-6 py-14 sm:px-12 sm:py-16 text-center relative overflow-hidden">
          <div className="absolute inset-0 bg-gradient-to-br from-seaglass/10 via-transparent to-copper/10 pointer-events-none"></div>
          <div className="relative">
            <p className="text-xs font-semibold uppercase tracking-widest text-seaglass mb-3">Ready to depart</p>
            <h2 className="font-serif text-3xl sm:text-4xl lg:text-5xl font-semibold tracking-tight text-chalk max-w-2xl mx-auto">Your next trip, organized in one calm brief</h2>
            <p className="text-mist mt-4 max-w-xl mx-auto text-sm sm:text-base">Your brief is grounded in real search results, tailored to your budget, and saved to your account history.</p>
            <div className="mt-8 flex justify-center">
              <Link href="/plan" className="btn-copper px-7 py-3.5 focus-ring">Start planning my trip</Link>
            </div>
          </div>
        </div>
      </div>

      <SiteFooter />
    </main>
  );
}
