"use client";

import Link from "next/link";
import { AccountControls } from "@/components/AccountControls";

export default function Home() {
  return (
    <main className="min-h-screen bg-background text-foreground">
      <header className="border-b border-border/50 backdrop-blur bg-background/80 fixed top-0 left-0 right-0 z-50">
        <div className="max-w-[1400px] mx-auto px-6 py-4 flex items-center justify-between flex-wrap gap-4">
          <Link href="/" className="flex items-center gap-2 font-semibold tracking-wider text-accent hover:text-accent/90 transition-colors">
            <svg width="32" height="32" viewBox="0 0 32 32" fill="none" className="shrink-0">
              <path d="M5 22.5 26.5 7l-6.1 19-4.1-7.1L5 22.5Z" stroke="currentColor" strokeLinejoin="round" strokeWidth="2" />
              <path d="m16.3 18.9 5.2-5.4" stroke="currentColor" strokeWidth="2" />
            </svg>
            <span>traveldesk</span>
          </Link>

          <nav className="hidden md:flex items-center gap-8">
            <a href="#how-it-works" className="main-nav-link">How it works</a>
            <a href="#report-construction" className="main-nav-link">Report construction</a>
            <a href="#features" className="main-nav-link">Features</a>
            <a href="#budget" className="main-nav-link">Budget tiers</a>
            <a href="#testimonials" className="main-nav-link">Testimonials</a>
          </nav>

          <AccountControls />
        </div>
      </header>

      {/* ==========================================
         HERO SECTION
         ========================================== */}
      
      <section className="relative py-24 md:py-32 lg:py-48 overflow-hidden">
        <div className="absolute inset-0 opacity-5">
          <svg width="100%" height="100%" viewBox="0 0 1400 800" fill="none">
            <defs>
              <pattern id="grain" width="20" height="20" patternUnits="userSpaceOnUse">
                <rect width="20" height="20" fill="currentColor" opacity="0.15"/>
                <path d="M0,20 L20,20 L20,0 L0,0 Z" fill="none" stroke="currentColor" strokeWidth="1" opacity="0.3"/>
              </pattern>
            </defs>
            <rect width="1400" height="800" fill="url(#grain)"/>
            <circle cx="400" cy="300" r="150" fill="var(--card)" opacity="0.3"/>
            <circle cx="1000" cy="500" r="100" fill="var(--card)" opacity="0.2"/>
          </svg>
        </div>

        <div className="max-w-[1400px] mx-auto px-6 lg:px-0 relative">
          <div className="grid lg:grid-cols-2 gap-12 items-center">
            <div>
              <p className="inline-flex items-center gap-1 px-2 py-1 rounded-full text-sm font-medium mb-6" style={{ background: 'rgba(15, 23, 42, 0.1)', color: 'var(--accent)' }}>
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <circle cx="12" cy="12" r="10"/>
                  <polyline points="12 6 12 12 16 18"/>
                </svg>
                Trusted by curious travelers worldwide
              </p>
              
              <h1 className="text-5xl lg:text-7xl font-light leading-[1.1] mb-6 break-normal">
                Shape your next trip,
                <span className="block">one sentence at a time.</span>
              </h1>
              
              <p className="text-lg lg:text-xl text-muted/60 mb-8 leading-relaxed">
                Tell us what you have in mind — a weekend getaway, a food-focused city break, 
                or a cultural deep-dive. TravelDesk researches flights, stays, and local insights 
                in the background, then crafts a practical day-by-day travel brief tailored to you.
              </p>
              
              <div className="flex flex-wrap gap-3">
                <Link href="/plan" className="btn btn-primary">
                  Start Planning Your Trip
                  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
                    <line x1="5" y1="12" x2="19" y2="12"/>
                    <polyline points="12 5 19 12 12 19"/>
                  </svg>
                </Link>
                <a href="#how-it-works" className="btn btn-ghost">
                  Learn How It Works
                  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
                    <polyline points="3 9 12 15 21 9"/>
                    <line x1="3" y1="12" x2="21" y2="12"/>
                  </svg>
                </a>
              </div>
            </div>
            
            <div className="lg:order-2 flex justify-center lg:justify-end">
              <div className="bg-card rounded-2xl p-8 lg:p-12 shadow-xl" style={{ maxWidth: '500px' }}>
                <h2 className="text-2xl lg:text-3xl font-medium mb-6 break-normal">Quick Plan</h2>
                <form className="space-y-4" onSubmit={(e) => e.preventDefault()} style={{ maxWidth: '500px' }}>
                  <textarea
                    placeholder="A week in Japan this spring, mixing quiet gardens, great food, and a couple of days in the mountains…"
                    rows={3}
                    className="w-full rounded-xl border border-border/50 px-4 py-3.5 text-base text-foreground placeholder-muted/60 focus:outline-none focus:border-accent transition-colors"
                    style={{ minHeight: '120px' }}
                  />
                  <div className="flex gap-3">
                    <button type="submit" className="flex-1 btn btn-primary">
                      Build My Trip
                    </button>
                    <button type="button" className="btn btn-ghost flex-1">
                      Or learn more
                    </button>
                  </div>
                </form>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* ==========================================
         HOW IT WORKS SECTION
         ========================================== */}
      
      <section id="how-it-works" className="py-24 md:py-32 lg:py-48 bg-background">
        <div className="max-w-[1400px] mx-auto px-6">
          <div className="text-center mb-12">
            <p className="inline-flex items-center gap-2 px-2 py-1 rounded-full text-sm font-medium mb-4" style={{ background: 'rgba(15, 23, 42, 0.05)', color: 'var(--accent)' }}>
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <circle cx="12" cy="12" r="10"/>
                <polyline points="12 6 12 12 16 18"/>
              </svg>
              A better way to begin
            </p>
            <h2 className="text-4xl md:text-5xl font-light leading-[1.2] mb-4">From daydream to departure.</h2>
            <p className="text-muted/60 max-w-2xl mx-auto">Tell us what you have in mind. We'll shape it into a practical trip plan, with the details that make a journey feel like yours.</p>
          </div>
          
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-6">
            <article className="group relative p-6 rounded-2xl border border-border/20 hover:border-accent/30 transition-colors group-hover:border-enter-scale-105">
              <div className="w-12 h-12 rounded-xl bg-accent/10 flex items-center justify-center mb-4 group-hover:bg-accent/20 transition-colors">
                <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M5 22.5 26.5 7l-6.1 19-4.1-7.1L5 22.5Z"/>
                  <path d="m16.3 18.9 5.2-5.4"/>
                </svg>
              </div>
              <h3 className="text-xl font-medium mb-2">Tell us the feeling</h3>
              <p className="text-muted/60 text-sm line-height-relaxed">
                A long weekend by the sea? A food-first city break? Start with whatever you know.
              </p>
            </article>
            
            <article className="group relative p-6 rounded-2xl border border-border/20 hover:border-accent/30 transition-colors group-hover:border-enter-scale-105">
              <div className="w-12 h-12 rounded-xl bg-accent/10 flex items-center justify-center mb-4 group-hover:bg-accent/20 transition-colors">
                <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <circle cx="12" cy="12" r="10"/>
                  <polyline points="12 6 12 12 16 18"/>
                </svg>
              </div>
              <h3 className="text-xl font-medium mb-2">We find your way</h3>
              <p className="text-muted/60 text-sm line-height-relaxed">
                Your request becomes a clear trip outline, shaped around your dates, budget, and interests.
              </p>
            </article>
            
            <article className="group relative p-6 rounded-2xl border border-border/20 hover:border-accent/30 transition-colors group-hover:border-enter-scale-105">
              <div className="w-12 h-12 rounded-xl bg-accent/10 flex items-center justify-center mb-4 group-hover:bg-accent/20 transition-colors">
                <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M12 22s8-4 12-8V5l2 2v12l-2 2-8-4-8 4 2 2v8z"/>
                </svg>
              </div>
              <h3 className="text-xl font-medium mb-2">Make it yours</h3>
              <p className="text-muted/60 text-sm line-height-relaxed">
                Get a useful day-by-day starting point, then make the journey your own.
              </p>
            </article>
          </div>
        </div>
      </section>

      {/* ==========================================
         REPORT CONSTRUCTION SECTION - THE CORE SECTION
         ========================================== */}
      
      <section id="report-construction" className="py-24 md:py-32 lg:py-48 bg-background">
        <div className="max-w-[1400px] mx-auto px-6">
          <div className="text-center mb-12">
            <p className="inline-flex items-center gap-2 px-2 py-1 rounded-full text-sm font-medium mb-4" style={{ background: 'rgba(15, 23, 42, 0.05)', color: 'var(--accent)' }}>
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <circle cx="12" cy="12" r="10"/>
                <polyline points="12 6 12 12 16 18"/>
              </svg>
              How your report is constructed
            </p>
            <h2 className="text-4xl md:text-5xl font-light leading-[1.2] mb-4">We turn your vision into a grounded journey.</h2>
            <p className="text-muted/60 max-w-2xl mx-auto">
              Every trip brief is the result of a carefully orchestrated search and synthesis process. 
              Below is the full pipeline of how TravelDesk constructs your personalized report.
            </p>
          </div>
          
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-12">
            {/* LEFT: The Timeline */}
            <div>
              <p className="text-sm font-medium mb-4 text-accent/60 uppercase tracking-wider">The Search &amp; Synthesis Pipeline</p>
              
              <div className="space-y-1">
                {/* Step 1 */}
                <div className="flex items-start gap-4 px-4 py-3 rounded-xl border-l-4 border-accent/40 bg-accent/5">
                  <div className="w-10 h-10 rounded-lg bg-accent flex items-center justify-center flex-shrink-0">
                    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="var(--bg)" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                      <circle cx="12" cy="12" r="9.5"/>
                      <path d="M8 14s1.5 2 4 2 4-2 4-2"/>
                      <line x1="9" y1="9" x2="9.01" y2="9"/>
                      <line x1="15" y1="9" x2="15.01" y2="9"/>
                      <line x1="9" y1="15" x2="9.01" y2="15"/>
                      <line x1="15" y1="15" x2="15.01" y2="15"/>
                    </svg>
                  </div>
                  <div>
                    <h4 className="font-medium">1. Parse Your Request</h4>
                    <p className="text-muted/60 text-sm">Your natural language query is parsed into a structured TripSpec — origin, destination, dates, budget tier, interests, and search plan.</p>
                  </div>
                </div>
                
                {/* Step 2 */}
                <div className="flex items-start gap-4 px-4 py-3 rounded-xl border-l-4 border-info/40 bg-info/5">
                  <div className="w-10 h-10 rounded-lg bg-info flex items-center justify-center flex-shrink-0">
                    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="var(--bg)" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                      <circle cx="12" cy="12" r="9.5"/>
                      <path d="M8 14s1.5 2 4 2 4-2 4-2"/>
                      <line x1="9" y1="9" x2="9.01" y2="9"/>
                      <line x1="15" y1="9" x2="15.01" y2="9"/>
                      <line x1="9" y1="15" x2="9.01" y2="15"/>
                      <line x1="15" y1="15" x2="15.01" y2="15"/>
                    </svg>
                  </div>
                  <div>
                    <h4 className="font-medium">2. Concurrent Searches</h4>
                    <p className="text-muted/60 text-sm">Independent search agents run simultaneously: flights via SerpAPI, hotels via SerpAPI, attractions via Tavily web search, and logistics/weather data. Each agent returns structured results.</p>
                  </div>
                </div>
                
                {/* Step 3 */}
                <div className="flex items-start gap-4 px-4 py-3 rounded-xl border-l-4 border-success/40 bg-success/5">
                  <div className="w-10 h-10 rounded-lg bg-success flex items-center justify-center flex-shrink-0">
                    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="var(--bg)" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                      <circle cx="12" cy="12" r="9.5"/>
                      <path d="M8 14s1.5 2 4 2 4-2 4-2"/>
                      <line x1="9" y1="9" x2="9.01" y2="9"/>
                      <line x1="15" y1="9" x2="15.01" y2="9"/>
                      <line x1="9" y1="15" x2="9.01" y2="15"/>
                      <line x1="15" y1="15" x2="15.01" y2="15"/>
                    </svg>
                  </div>
                  <div>
                    <h4 className="font-medium">3. Intelligence Merge</h4>
                    <p className="text-muted/60 text-sm">Results are merged and de-duplicated. Irrelevant or contradictory data is filtered out. Only the most relevant flights, hotels, and attractions are kept for the itinerary.</p>
                  </div>
                </div>
                
                {/* Step 4 */}
                <div className="flex items-start gap-4 px-4 py-3 rounded-xl border-l-4 border-warning/40 bg-warning/5">
                  <div className="w-10 h-10 rounded-lg bg-warning flex items-center justify-center flex-shrink-0">
                    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="var(--bg)" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                      <circle cx="12" cy="12" r="9.5"/>
                      <path d="M8 14s1.5 2 4 2 4-2 4-2"/>
                      <line x1="9" y1="9" x2="9.01" y2="9"/>
                      <line x1="15" y1="9" x2="15.01" y2="9"/>
                      <line x1="9" y1="15" x2="9.01" y2="15"/>
                      <line x1="15" y1="15" x2="15.01" y2="15"/>
                    </svg>
                  </div>
                  <div>
                    <h4 className="font-medium">4. Itinerary Generation</h4>
                    <p className="text-muted/60 text-sm">The planner agent transforms the merged search results into a practical, geographically grouped day-by-day itinerary. It optimizes for travel time, budget, and user interests.</p>
                  </div>
                </div>
                
                {/* Step 5 */}
                <div className="flex items-start gap-4 px-4 py-3 rounded-xl border-l-4 border-muted/40 bg-muted/5">
                  <div className="w-10 h-10 rounded-lg bg-muted flex items-center justify-center flex-shrink-0">
                    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="var(--bg)" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                      <circle cx="12" cy="12" r="9.5"/>
                      <path d="M8 14s1.5 2 4 2 4-2 4-2"/>
                      <line x1="9" y1="9" x2="9.01" y2="9"/>
                      <line x1="15" y1="9" x2="15.01" y2="9"/>
                      <line x1="9" y1="15" x2="9.01" y2="15"/>
                      <line x1="15" y1="15" x2="15.01" y2="15"/>
                    </svg>
                  </div>
                  <div>
                    <h4 className="font-medium">5. Synthesizer Polish</h4>
                    <p className="text-muted/60 text-sm">The Markdown synthesizer formats the itinerary with natural language flow, local tips, pricing estimates, and citation-style references. It produces a reader-friendly brief that feels handcrafted.</p>
                  </div>
                </div>
                
                {/* Step 6 */}
                <div className="flex items-start gap-4 px-4 py-3 rounded-xl border-l-4 border-accent/40 bg-accent/5">
                  <div className="w-10 h-10 rounded-lg bg-accent flex items-center justify-center flex-shrink-0">
                    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="var(--bg)" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                      <circle cx="12" cy="12" r="9.5"/>
                      <path d="M8 14s1.5 2 4 2 4-2 4-2"/>
                      <line x1="9" y1="9" x2="9.01" y2="9"/>
                      <line x1="15" y1="9" x2="15.01" y2="9"/>
                      <line x1="9" y1="15" x2="9.01" y2="15"/>
                      <line x1="15" y1="15" x2="15.01" y2="15"/>
                    </svg>
                  </div>
                  <div>
                    <h4 className="font-medium">6. Quality Review</h4>
                    <p className="text-muted/60 text-sm">Final pass checks for logical consistency, price reasonableness, geographic coherence, and that all user interests are represented. Any gaps are flagged for re-search.</p>
                  </div>
                </div>
                
                {/* Step 7 */}
                <div className="flex items-start gap-4 px-4 py-3 rounded-xl border-l-4 border-border/40 bg-border/5">
                  <div className="w-10 h-10 rounded-lg bg-border flex items-center justify-center flex-shrink-0">
                    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="var(--bg)" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                      <circle cx="12" cy="12" r="9.5"/>
                      <path d="M8 14s1.5 2 4 2 4-2 4-2"/>
                      <line x1="9" y1="9" x2="9.01" y2="9"/>
                      <line x1="15" y1="9" x2="15.01" y2="9"/>
                      <line x1="9" y1="15" x2="9.01" y2="15"/>
                      <line x1="15" y1="15" x2="15.01" y2="15"/>
                    </svg>
                  </div>
                  <div>
                    <h4 className="font-medium">7. Delivery</h4>
                    <p className="text-muted/60 text-sm">Your complete trip brief is delivered as structured data and beautiful Markdown — ready to read, share, or use as the foundation for your actual booking flow.</p>
                  </div>
                </div>
              </div>
            </div>
            
            {/* RIGHT: Provider Information */}
            <div>
              <p className="text-sm font-medium mb-4 text-accent/60 uppercase tracking-wider">Powered by Trusted Providers</p>
              
              <div className="grid grid-cols-2 gap-4 mb-8">
                <div className="rounded-xl p-4 border border-border/20 hover:border-accent/30 transition-colors">
                  <div className="w-10 h-10 rounded-xl bg-accent/10 flex items-center justify-center mb-3">
                    <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="accent" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                      <rect x="1" y="3" width="15" height="11"/>
                      <path d="M1 8l4 4 4-4M8 1l5 5M15 8l4 4 4-4M10 15L8 19 12 21 16 15"/>
                    </svg>
                  </div>
                  <h4 className="font-medium mb-2">SerpAPI</h4>
                  <p className="text-muted/60 text-sm">Flight and hotel search with live pricing, availability, and schedules from major carriers and property networks.</p>
                </div>
                
                <div className="rounded-xl p-4 border border-border/20 hover:border-accent/30 transition-colors">
                  <div className="w-10 h-10 rounded-xl bg-accent/10 flex items-center justify-center mb-3">
                    <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="accent" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                      <circle cx="12" cy="12" r="10"/>
                      <line x1="8" y1="12" x2="21" y2="12"/>
                      <line x1="12" y1="8" x2="12" y2="21"/>
                    </svg>
                  </div>
                  <h4 className="font-medium mb-2">Tavily</h4>
                  <p className="text-muted/60 text-sm">Web search for attractions, logistics, and weather information with current, grounded results and source citations.</p>
                </div>
                
                <div className="rounded-xl p-4 border border-border/20 hover:border-accent/30 transition-colors">
                  <div className="w-10 h-10 rounded-xl bg-accent/10 flex items-center justify-center mb-3">
                    <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="accent" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                      <circle cx="12" cy="12" r="9.5"/>
                      <path d="M8 14s1.5 2 4 2 4-2 4-2"/>
                      <line x1="9" y1="9" x2="9.01" y2="9"/>
                      <line x1="15" y1="9" x2="15.01" y2="9"/>
                      <line x1="9" y1="15" x2="9.01" y2="15"/>
                      <line x1="15" y1="15" x2="15.01" y2="15"/>
                    </svg>
                  </div>
                  <h4 className="font-medium mb-2">OpenRouter / LiteLLM</h4>
                  <p className="text-muted/60 text-sm">LLM orchestration for agent coordination, structured output generation, and Markdown synthesis with configurable model routing.</p>
                </div>
              </div>
              
              <div className="pt-8 border-t border-border/20">
                <p className="text-sm font-medium mb-2">Data freshness</p>
                <p className="text-muted/60 text-xs">
                  Flight and hotel prices are indicative and subject to change. Weather and attraction 
                  information is refreshed at plan time. All provider data is clearly marked and 
                  distinguishable from estimates within your brief.
                </p>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* ==========================================
         FEATURES SECTION
         ========================================== */}
      
      <section id="features" className="py-24 md:py-32 lg:py-48 bg-background">
        <div className="max-w-[1400px] mx-auto px-6">
          <div className="grid lg:grid-cols-2 gap-12 items-center">
            <div>
              <p className="inline-flex items-center gap-2 px-2 py-1 rounded-full text-sm font-medium mb-4" style={{ background: 'rgba(15, 23, 42, 0.05)', color: 'var(--accent)' }}>
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <circle cx="12" cy="12" r="10"/>
                  <polyline points="12 6 12 12 16 18"/>
                </svg>
                Powerful features
              </p>
              <h2 className="text-4xl md:text-5xl font-light leading-[1.2] mb-4">Everything you need in one brief.</h2>
              <p className="text-muted/60 mb-6 leading-relaxed">
                TravelDesk doesn't just give you a list — it gives you a practical, usable plan 
                that respects your time, budget, and preferences.
              </p>
              <ul className="space-y-3 text-muted/60 line-height-relaxed">
                <li className="flex items-start gap-3">
                  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="success" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                    <polyline points="20 6 9 17 4 12"/>
                  </svg>
                  <span>Day-by-day itinerary with geographic grouping</span>
                </li>
                <li className="flex items-start gap-3">
                  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="success" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                    <polyline points="20 6 9 17 4 12"/>
                  </svg>
                  <span>Budget-aligned recommendations</span>
                </li>
                <li className="flex items-start gap-3">
                  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="success" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                    <polyline points="20 6 9 17 4 12"/>
                  </svg>
                  <span>Real-time flight &amp; hotel data</span>
                </li>
                <li className="flex items-start gap-3">
                  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="success" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                    <polyline points="20 6 9 17 4 12"/>
                  </svg>
                  <span>Weather &amp; logistics insights</span>
                </li>
                <li className="flex items-start gap-3">
                  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="success" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                    <polyline points="20 6 9 17 4 12"/>
                  </svg>
                  <span>Interests-based personalization</span>
                </li>
                <li className="flex items-start gap-3">
                  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="success" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                    <polyline points="20 6 9 17 4 12"/>
                  </svg>
                  <span>Search status &amp; notes transparency</span>
                </li>
              </ul>
            </div>
            
            <div className="space-y-8">
              <div className="rounded-2xl p-6 border border-border/20 hover:border-accent/30 transition-colors">
                <div className="w-14 h-14 rounded-2xl bg-accent/10 flex items-center justify-center mb-4">
                  <svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="accent" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                    <rect x="1" y="3" width="15" height="11"/>
                    <path d="M1 8l4 4 4-4M8 1l5 5M15 8l4 4 4-4M10 15L8 19 12 21 16 15"/>
                  </svg>
                </div>
                <h3 className="font-medium mb-3">Geo-grouped itinerary</h3>
                <p className="text-muted/60 text-sm">
                  Your days are organized by location, minimizing transit time and maximizing 
                  exploration efficiency. Each day includes dining, sights, and practical tips.
                </p>
              </div>
              
              <div className="rounded-2xl p-6 border border-border/20 hover:border-accent/30 transition-colors">
                <div className="w-14 h-14 rounded-2xl bg-accent/10 flex items-center justify-center mb-4">
                  <svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="accent" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                    <circle cx="12" cy="12" r="10"/>
                    <polyline points="8 12 12 16 16 12"/>
                  </svg>
                </div>
                <h3 className="font-medium mb-3">Budget tier alignment</h3>
                <p className="text-muted/60 text-sm">
                  Recommendations are filtered and priced according to your chosen budget tier: 
                  budget, mid-range, or luxury. No unexpected price surprises.
                </p>
              </div>
              
              <div className="rounded-2xl p-6 border border-border/20 hover:border-accent/30 transition-colors">
                <div className="w-14 h-14 rounded-2xl bg-accent/10 flex items-center justify-center mb-4">
                  <svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="accent" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                    <circle cx="12" cy="12" r="9.5"/>
                    <path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-1.73-1H5a2 2 0 0 0-1 1.73l7 4a2 2 0 0 0 1 1.73v8z"/>
                    <polyline points="3 10 12 15 21 10"/>
                    <line x1="12" y1="22" x2="12" y2="12"/>
                  </svg>
                </div>
                <h3 className="font-medium mb-3">Live search status</h3>
                <p className="text-muted/60 text-sm">
                  Each search component shows its status — completed, no results, skipped, or failed. 
                  You always know what's been found and what wasn't.
                </p>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* ==========================================
         BUDGET TIERS SECTION
         ========================================== */}
      
      <section id="budget" className="py-24 md:py-32 lg:py-48 bg-background">
        <div className="max-w-[1400px] mx-auto px-6">
          <div className="text-center mb-12">
            <p className="inline-flex items-center gap-2 px-2 py-1 rounded-full text-sm font-medium mb-4" style={{ background: 'rgba(15, 23, 42, 0.05)', color: 'var(--accent)' }}>
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <circle cx="12" cy="12" r="10"/>
                <polyline points="12 6 12 12 16 18"/>
              </svg>
              Budget tiers explained
            </p>
            <h2 className="text-4xl md:text-5xl font-light leading-[1.2] mb-4">Your budget, your journey.</h2>
            <p className="text-muted/60 max-w-xl mx-auto">
              Choose the tier that matches your style. Every recommendation — from flights to 
              dining — is filtered and priced to match your expectations.
            </p>
          </div>
          
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <article className="group rounded-2xl p-8 text-center border-l-4 group-hover:border-accent/30 transition-colors" style={{ background: 'linear-gradient(135deg, #f0f4f8, #e2e8f0)' }}>
              <div className="w-16 h-16 rounded-2xl mx-auto mb-6 flex items-center justify-center" style={{ background: 'ecfdf5', color: '#10b981' }}>
                <svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="var(--accent)" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <circle cx="12" cy="12" r="10"/>
                  <line x1="8" y1="12" x2="21" y2="12"/>
                  <line x1="12" y1="8" x2="12" y2="21"/>
                </svg>
              </div>
              <h3 className="text-2xl md:text-3xl font-light mb-2">Budget</h3>
              <p className="text-muted/60 text-base">
                Great for spontaneous trips, backpacking adventures, or cost-conscious travel. 
                We find affordable flights, value accommodations, and free/low-cost attractions.
              </p>
              <ul className="mt-4 inline-flex gap-2 justify-center flex-wrap">
                <li className="px-3 py-1 text-xs font-medium rounded bg-accent/10 text-accent">$0-500/person</li>
                <li className="px-3 py-1 text-xs font-medium rounded bg-accent/10 text-accent">$500-1000/person</li>
              </ul>
            </article>
            
            <article className="group rounded-2xl p-8 text-center border-l-4 group-hover:border-accent/30 transition-colors" style={{ background: 'linear-gradient(135deg, #f0fdf4, #dcfce7)' }}>
              <div className="w-16 h-16 rounded-2xl mx-auto mb-6 flex items-center justify-center" style={{ background: '#d1e8e2', color: '#3b82f6' }}>
                <svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="var(--accent)" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <circle cx="12" cy="12" r="10"/>
                  <line x1="8" y1="12" x2="21" y2="12"/>
                  <line x1="12" y1="8" x2="12" y2="21"/>
                </svg>
              </div>
              <h3 className="text-2xl md:text-3xl font-light mb-2">Mid-range</h3>
              <p className="text-muted/60 text-base">
                The sweet spot for comfortable travel — quality hotels, good flights, and curated 
                attractions with excellent value for money.
              </p>
              <ul className="mt-4 inline-flex gap-2 justify-center flex-wrap">
                <li className="px-3 py-1 text-xs font-medium rounded bg-accent/10 text-accent">$1000-2000/person</li>
                <li className="px-3 py-1 text-xs font-medium rounded bg-accent/10 text-accent">$2000-3500/person</li>
              </ul>
            </article>
            
            <article className="group rounded-2xl p-8 text-center border-l-4 group-hover:border-accent/30 transition-colors" style={{ background: 'linear-gradient(135deg, #faf0ff, #f4e8f0)' }}>
              <div className="w-16 h-16 rounded-2xl mx-auto mb-6 flex items-center justify-center" style={{ background: '#faf0f5', color: '#ec4899' }}>
                <svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="var(--accent)" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <circle cx="12" cy="12" r="10"/>
                  <line x1="8" y1="12" x2="21" y2="12"/>
                  <line x1="12" y1="8" x2="12" y2="21"/>
                </svg>
              </div>
              <h3 className="text-2xl md:text-3xl font-light mb-2">Luxury</h3>
              <p className="text-muted/60 text-base">
                Premium experiences, business-class flights, five-star accommodations, and 
                exclusive access to top attractions and dining.
              </p>
              <ul className="mt-4 inline-flex gap-2 justify-center flex-wrap">
                <li className="px-3 py-1 text-xs font-medium rounded bg-accent/10 text-accent">$3500+/person</li>
                <li className="px-3 py-1 text-xs font-medium rounded bg-accent/10 text-accent">Custom &amp; bespoke</li>
              </ul>
            </article>
          </div>
        </div>
      </section>

      {/* ==========================================
         TESTIMONIALS SECTION
         ========================================== */}
      
      <section id="testimonials" className="py-24 md:py-32 lg:py-48 bg-bg-deep">
        <div className="max-w-[1400px] mx-auto px-6">
          <div className="text-center mb-12">
            <p className="inline-flex items-center gap-2 px-2 py-1 rounded-full text-sm font-medium mb-4" style={{ background: 'rgba(15, 23, 42, 0.05)', color: 'var(--accent)' }}>
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <circle cx="12" cy="12" r="10"/>
                <polyline points="12 6 12 12 16 18"/>
              </svg>
              What travelers say
            </p>
            <h2 className="text-4xl md:text-5xl font-light leading-[1.2] mb-4">Stories from the road.</h2>
          </div>
          
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <article className="rounded-2xl p-6 border border-border/20 hover:border-accent/30 transition-colors bg-card">
              <div className="flex items-start gap-4">
                <div className="w-10 h-10 rounded-full bg-accent/10 flex items-center justify-center flex-shrink-0">
                  <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="accent" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                    <polyline points="20 6 9 17 4 12"/>
                  </svg>
                </div>
                <div>
                  <p className="text-muted/60 mb-3 line-height-relaxed">
                    "TravelDesk turned my vague idea of 'a trip to Japan' into a concrete, 
                    day-by-day itinerary that actually worked. The geo-grouping was spot-on."
                  </p>
                  <div className="flex items-center gap-3">
                    <div className="w-8 h-8 rounded-full bg-gradient-to-br from-accent to-bg flex items-center justify-center text-xs font-bold">
                      AB
                    </div>
                    <div>
                      <p className="font-medium">Alex B.</p>
                      <p className="text-sm text-muted/60">Tokyo, Japan</p>
                    </div>
                  </div>
                </div>
              </div>
            </article>
            
            <article className="rounded-2xl p-6 border border-border/20 hover:border-accent/30 transition-colors bg-card">
              <div className="flex items-start gap-4">
                <div className="w-10 h-10 rounded-full bg-accent/10 flex items-center justify-center flex-shrink-0">
                  <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="accent" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                    <polyline points="20 6 9 17 4 12"/>
                  </svg>
                </div>
                <div>
                  <p className="text-muted/60 mb-3 line-height-relaxed">
                    "The budget tier filtering was incredibly accurate — we stayed well within budget 
                    and still got great recommendations for food and culture."
                  </p>
                  <div className="flex items-center gap-3">
                    <div className="w-8 h-8 rounded-full bg-gradient-to-br from-accent to-bg flex items-center justify-center text-xs font-bold">
                      MC
                    </div>
                    <div>
                      <p className="font-medium">Maria C.</p>
                      <p className="text-sm text-muted/60">Lisbon, Portugal</p>
                    </div>
                  </div>
                </div>
              </div>
            </article>
            
            <article className="rounded-2xl p-6 border border-border/20 hover:border-accent/30 transition-colors bg-card">
              <div className="flex items-start gap-4">
                <div className="w-10 h-10 rounded-full bg-accent/10 flex items-center justify-center flex-shrink-0">
                  <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="accent" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                    <polyline points="20 6 9 17 4 12"/>
                  </svg>
                </div>
                <div>
                  <p className="text-muted/60 mb-3 line-height-relaxed">
                    "I love that every search result is labeled with its status. I know exactly 
                    which flights were found and which attractions had no availability."
                  </p>
                  <div className="flex items-center gap-3">
                    <div className="w-8 h-8 rounded-full bg-gradient-to-br from-accent to-bg flex items-center justify-center text-xs font-bold">
                      JS
                    </div>
                    <div>
                      <p className="font-medium">Jordan S.</p>
                      <p className="text-sm text-muted/60">Portland, OR</p>
                    </div>
                  </div>
                </div>
              </div>
            </article>
          </div>
        </div>
      </section>

      {/* ==========================================
         CTA SECTION
         ========================================== */}
      
      <section className="py-24 md:py-32 lg:py-48">
        <div className="relative max-w-[800px] mx-auto text-center px-6 z-10">
          <h2 className="text-5xl md:text-6xl font-light leading-[1.1] mb-6 text-bg">Start your next adventure.</h2>
          <p className="text-muted/60 text-lg mb-8 max-w-2xl mx-auto leading-relaxed">
            Tell us what you have in mind — we'll handle the research, planning, and writing. 
            Your personalized trip brief is just a sentence away.
          </p>
          <div className="flex flex-col sm:flex-row gap-4 justify-center">
            <a href="/plan" className="btn btn-primary px-8 py-3">
              Begin Your Trip Plan
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
                <line x1="5" y1="12" x2="19" y2="12"/>
                <polyline points="12 5 19 12 12 19"/>
              </svg>
            </a>
            <a href="#how-it-works" className="btn btn-secondary px-8 py-3">
              Learn More
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
                <polyline points="3 9 12 15 21 9"/>
                <line x1="3" y1="12" x2="21" y2="12"/>
              </svg>
            </a>
          </div>
        </div>
      </section>

      {/* ==========================================
         FOOTER
         ========================================== */}
      
      <footer className="border-t border-border/20 py-12 bg-bg-deep">
        <div className="max-w-[1400px] mx-auto px-6">
          <div className="grid grid-cols-1 lg:grid-cols-4 gap-8 mb-8">
            <div className="col-span-1 lg:col-span-2">
              <Link href="/" className="flex items-center gap-2 font-semibold tracking-wider text-accent hover:text-accent/90 transition-colors">
                <svg width="32" height="32" viewBox="0 0 32 32" fill="none" className="shrink-0">
                  <path d="M5 22.5 26.5 7l-6.1 19-4.1-7.1L5 22.5Z" stroke="currentColor" strokeLinejoin="round" strokeWidth="2" />
                  <path d="m16.3 18.9 5.2-5.4" stroke="currentColor" strokeWidth="2" />
                </svg>
                <span>traveldesk</span>
              </Link>
              <p className="mt-4 text-muted/60 text-sm">Thoughtful journeys begin with a good question.</p>
            </div>
            
            <div>
              <h4 className="font-medium mb-4">Quick links</h4>
              <nav className="space-y-2">
                <a href="#how-it-works" className="text-muted/60 hover:text-foreground transition-colors text-sm">How it works</a>
                <a href="#report-construction" className="text-muted/60 hover:text-foreground transition-colors text-sm">Report construction</a>
                <a href="#features" className="text-muted/60 hover:text-foreground transition-colors text-sm">Features</a>
                <a href="#budget" className="text-muted/60 hover:text-foreground transition-colors text-sm">Budget tiers</a>
                <a href="#testimonials" className="text-muted/60 hover:text-foreground transition-colors text-sm">Testimonials</a>
              </nav>
            </div>
            
            <div>
              <h4 className="font-medium mb-4">Company</h4>
              <nav className="space-y-2">
                <a href="#!" className="text-muted/60 hover:text-foreground transition-colors text-sm">About</a>
                <a href="#!" className="text-muted/60 hover:text-foreground transition-colors text-sm">Privacy</a>
                <a href="#!" className="text-muted/60 hover:text-foreground transition-colors text-sm">Terms</a>
              </nav>
            </div>
            
            <div>
              <h4 className="font-medium mb-4">Connect</h4>
              <nav className="space-y-2">
                <a href="#!" className="text-muted/60 hover:text-foreground transition-colors text-sm">Twitter</a>
                <a href="#!" className="text-muted/60 hover:text-foreground transition-colors text-sm">Product Hunt</a>
              </nav>
            </div>
          </div>
          
          <div className="pt-8 border-t border-border/20 flex flex-col lg:flex-row justify-between align-items-center gap-4 text-muted/60 text-sm">
            <span>2026 TravelDesk. Made for curious people.</span>
            <span>✕</span>
          </div>
        </div>
      </footer>
    </main>
  );
}