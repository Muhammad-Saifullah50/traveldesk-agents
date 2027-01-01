"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { useAuth } from "@clerk/nextjs";
import { AccountControls } from "@/components/AccountControls";
import { BookingPanel } from "@/components/BookingPanel";

type TripSpec = {
  origin: string;
  destination: string;
  dates: string;
  budget_tier: "budget" | "mid-range" | "luxury";
  interests: string[];
  search_plan: string[];
};

type AgentUsage = {
  agent: string;
  model: string;
  requests: number;
  priced_requests: number;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  cost_usd: number | null;
};

type UsageSummary = {
  requests: number;
  priced_requests: number;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  cached_tokens: number;
  reasoning_tokens: number;
  cost_usd: number | null;
  cost_source: "openrouter" | null;
  by_agent: AgentUsage[];
};

type Offer = Record<string, unknown> & { offer_id?: string; kind?: string };

type PlanResponse = {
  status: "success";
  spec: TripSpec;
  itinerary_markdown: string;
  search_status?: Record<string, string>;
  search_notes?: string[];
  usage?: UsageSummary | null;
  flight_offers?: Offer[];
  hotel_offers?: Offer[];
};

type JobStatus = "pending" | "running" | "needs_input" | "succeeded" | "failed";
type StepStatus = "pending" | "running" | "needs_input" | "completed" | "skipped" | "failed";
type PlanStep = { key: string; label: string; status: StepStatus; detail: string | null };
type PlanJob = {
  id: string;
  status: JobStatus;
  steps: PlanStep[];
  result: PlanResponse | null;
  usage?: UsageSummary | null;
  error: string | null;
};

const SEARCH_LABELS: Record<string, string> = {
  flights: "Flights",
  hotels: "Hotels",
  attractions: "Attractions",
  logistics: "Logistics & weather",
};
const SEARCH_STATUS_LABELS: Record<string, string> = {
  completed: "Found",
  no_results: "No results",
  skipped: "Skipped",
  failed: "Failed",
  unavailable: "Unavailable",
};

function formatCost(cost: number | null) {
  if (cost === null) return "Unavailable";
  if (cost === 0) return "$0.00";
  if (cost < 0.01) return `$${cost.toFixed(6).replace(/0+$/, "").replace(/\.$/, "")}`;
  return `$${cost.toFixed(4)}`;
}

function apiBaseUrl() {
  return (process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000").replace(/\/+$/, "");
}

function getErrorMessage(payload: unknown, fallback: string) {
  if (payload && typeof payload === "object" && "detail" in payload && typeof (payload as { detail?: unknown }).detail === "string") {
    return ((payload as { detail: string }).detail).slice(0, 300);
  }
  return fallback;
}

function isUsageSummary(value: unknown): value is UsageSummary {
  if (!value || typeof value !== "object") return false;
  const u = value as Partial<UsageSummary>;
  return typeof u.requests === "number" && typeof u.total_tokens === "number" && Array.isArray(u.by_agent);
}

function isPlanResponse(value: unknown): value is PlanResponse {
  if (!value || typeof value !== "object") return false;
  const r = value as Partial<PlanResponse>;
  const s = r.spec;
  return r.status === "success" && typeof r.itinerary_markdown === "string" && !!s && typeof s.origin === "string" && typeof s.destination === "string" && typeof s.dates === "string" && typeof s.budget_tier === "string" && Array.isArray(s.interests) && Array.isArray(s.search_plan);
}

function isPlanJob(value: unknown): value is PlanJob {
  if (!value || typeof value !== "object") return false;
  const j = value as Partial<PlanJob>;
  return typeof j.id === "string" && typeof j.status === "string" && (j.result === null || j.result === undefined || isPlanResponse(j.result));
}

function UsageCard({ usage, title = "LLM usage" }: { usage: UsageSummary; title?: string }) {
  const costAvailable = usage.cost_usd !== null;
  return (
    <div aria-label={title} className="liquid-glass rounded-2xl p-5">
      <div className="flex items-center justify-between gap-2 mb-3">
        <p className="text-xs font-semibold uppercase tracking-wider text-chalk">{title}</p>
        <span className="text-[11px] text-mist">Provider-reported</span>
      </div>
      <div className="grid grid-cols-3 gap-3 text-xs mb-3">
        <div className="bg-obsidian/60 border border-white/10 rounded-xl p-3"><span className="text-mist block text-[11px]">Calls</span><strong className="text-chalk text-sm">{usage.requests.toLocaleString()}</strong></div>
        <div className="bg-obsidian/60 border border-white/10 rounded-xl p-3"><span className="text-mist block text-[11px]">Tokens</span><strong className="text-chalk text-sm">{usage.total_tokens.toLocaleString()}</strong></div>
        <div className="bg-obsidian/60 border border-white/10 rounded-xl p-3"><span className="text-mist block text-[11px]">Total cost</span><strong className="text-chalk text-sm">{costAvailable ? formatCost(usage.cost_usd) : "Unavailable"}</strong></div>
      </div>
      {!costAvailable && <p className="text-[11px] text-mist mb-3">OpenRouter did not report a cost for every call, so a total cost is not shown.</p>}
      {usage.by_agent.length > 0 && (
        <div className="space-y-1.5 text-[11px] border-t border-white/10 pt-3">
          {usage.by_agent.map((agent) => (
            <div key={`${agent.agent}-${agent.model}`} className="flex justify-between gap-2">
              <span className="text-chalk/90">{agent.agent}</span>
              <span className="text-mist">{agent.requests} {agent.requests === 1 ? "call" : "calls"} · {agent.total_tokens.toLocaleString()} tokens · {agent.cost_usd === null ? "cost unavailable" : formatCost(agent.cost_usd)}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export function TripPlanView({ planId }: { planId: string }) {
  const { getToken } = useAuth();
  const [job, setJob] = useState<PlanJob | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    async function load() {
      setLoading(true);
      setError("");
      try {
        const token = await getToken();
        if (!token) throw new Error("Your session has expired. Sign in again to continue.");
        const response = await fetch(`${apiBaseUrl()}/plan/trips/${encodeURIComponent(planId)}`, {
          headers: { Authorization: `Bearer ${token}` },
        });
        const payload: unknown = await response.json().catch(() => null);
        if (!response.ok) {
          throw new Error(getErrorMessage(payload, `We couldn't load that trip (error ${response.status}).`));
        }
        if (!isPlanJob(payload) || !payload.result) throw new Error("The planning service returned an unexpected response. Please try again.");
        if (!cancelled) setJob(payload);
      } catch (e) {
        if (!cancelled) setError(e instanceof Error ? e.message : "Something went wrong. Please try again.");
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    void load();
    return () => { cancelled = true; };
  }, [getToken, planId]);

  const result = job?.result ?? null;
  const usage = result?.usage ?? job?.usage ?? null;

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
              <span className="text-[11px] uppercase tracking-widest text-mist font-medium hidden sm:block mt-0.5">Saved trip</span>
            </div>
          </Link>
          <nav aria-label="Main navigation" className="hidden md:flex items-center gap-7 text-sm font-medium text-mist">
            <Link href="/" className="hover:text-chalk transition-colors">Home</Link>
            <Link href="/plan" className="hover:text-chalk transition-colors">Trip planner</Link>
          </nav>
          <AccountControls />
        </div>
      </header>

      <div className="flex-1 max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 lg:py-12 w-full">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 mb-6">
          <Link href="/plan" className="inline-flex items-center gap-2 text-sm font-medium text-mist hover:text-chalk transition-colors self-start focus-ring rounded-full px-3 py-1.5 -ml-3 hover:bg-white/5">
            <svg className="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="m15 18-6-6 6-6"/></svg>
            Back to planner
          </Link>
          <Link href="/plan" className="inline-flex items-center gap-1.5 text-xs font-semibold bg-copper hover:bg-copperdark text-white px-4 py-2 rounded-full shadow-lg shadow-copper/20 transition-colors focus-ring">
            Plan a new trip
          </Link>
        </div>

        {loading && (
          <div className="liquid-glass rounded-2xl p-10 text-center">
            <p className="text-sm text-mist" aria-live="polite">Loading your saved trip…</p>
          </div>
        )}

        {!loading && error && (
          <div className="liquid-glass rounded-2xl p-10 text-center">
            <h1 className="font-serif text-2xl font-semibold text-chalk mb-2">Couldn&apos;t open this trip</h1>
            <p className="text-sm text-mist max-w-md mx-auto mb-6" role="alert">{error}</p>
            <Link href="/plan" className="bg-copper hover:bg-copperdark text-white text-sm font-semibold px-6 py-2.5 rounded-full transition-colors focus-ring inline-flex">Return to planner</Link>
          </div>
        )}

        {!loading && result && (
          <div className="space-y-6 animate-fade-up">
            <div className="liquid-glass-strong rounded-3xl p-6 sm:p-8 lg:p-10 relative overflow-hidden">
              <div className="absolute inset-0 bg-gradient-to-br from-seaglass/10 via-transparent to-copper/10 pointer-events-none"></div>
              <div className="relative flex flex-col lg:flex-row lg:items-end justify-between gap-6">
                <div className="space-y-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-white/10 border border-white/15 text-xs font-semibold text-chalk">{result.spec.origin} &rarr; {result.spec.destination}</span>
                    <span className="px-3 py-1 rounded-full bg-seaglass/15 border border-seaglass/30 text-seaglass text-xs font-semibold capitalize">{result.spec.budget_tier}</span>
                    <span className="px-3 py-1 rounded-full bg-white/5 border border-white/10 text-mist text-xs font-medium">{result.spec.dates}</span>
                  </div>
                  <p className="text-[11px] font-semibold uppercase tracking-widest text-seaglass">Saved travel brief</p>
                  <h1 className="font-serif text-3xl sm:text-4xl lg:text-5xl font-semibold text-chalk tracking-tight">{result.spec.destination}</h1>
                  {result.spec.interests.length > 0 && (
                    <div className="flex flex-wrap gap-1.5 pt-1">
                      {result.spec.interests.map((interest, i) => (
                        <span key={`${interest}-${i}`} className="px-2.5 py-1 rounded-full bg-white/5 border border-white/10 text-chalk/90 text-[11px]">{interest}</span>
                      ))}
                    </div>
                  )}
                </div>
                <div className="text-left lg:text-right shrink-0">
                  <p className="text-[11px] uppercase tracking-widest text-mist">Trip ID</p>
                  <p className="text-sm font-semibold text-chalk font-mono">{job?.id}</p>
                </div>
              </div>
            </div>

            <div className="grid lg:grid-cols-12 gap-8 items-start">
              <article className="lg:col-span-8 liquid-glass rounded-3xl p-6 sm:p-8 lg:p-10">
                <div className="flex flex-wrap items-center justify-between gap-3 border-b border-white/10 pb-4 mb-2">
                  <span className="text-xs font-semibold uppercase tracking-widest text-copper">TravelDesk Concierge Brief</span>
                  <span className="text-[11px] text-mist">Indicative pricing &amp; timings &mdash; confirm before booking</span>
                </div>
                {result.itinerary_markdown.trim() ? (
                  <div className="brief-prose">
                    <ReactMarkdown remarkPlugins={[remarkGfm]} skipHtml>{result.itinerary_markdown}</ReactMarkdown>
                  </div>
                ) : (
                  <p className="text-sm text-mist py-8">No itinerary details were returned for this saved trip.</p>
                )}
                <p className="mt-8 pt-5 border-t border-white/10 text-xs text-mist leading-relaxed">
                  <strong className="text-chalk">Disclaimer:</strong> Prices, opening hours, and availability are indicative and refreshed at plan time. Always confirm directly with airlines, hotels, and venues before booking.
                </p>
              </article>

              <aside className="lg:col-span-4 space-y-5 lg:sticky lg:top-24">
                <div className="liquid-glass rounded-2xl p-5">
                  <p className="text-xs font-semibold uppercase tracking-wider text-mist mb-3">Trip snapshot</p>
                  <dl className="space-y-2.5 text-xs">
                    <div className="flex justify-between gap-2"><dt className="text-mist">Origin</dt><dd className="font-semibold text-chalk text-right">{result.spec.origin}</dd></div>
                    <div className="flex justify-between gap-2"><dt className="text-mist">Destination</dt><dd className="font-semibold text-chalk text-right">{result.spec.destination}</dd></div>
                    <div className="flex justify-between gap-2"><dt className="text-mist">Dates</dt><dd className="font-semibold text-chalk text-right">{result.spec.dates}</dd></div>
                    <div className="flex justify-between gap-2"><dt className="text-mist">Budget tier</dt><dd className="font-semibold text-chalk text-right capitalize">{result.spec.budget_tier}</dd></div>
                  </dl>
                </div>

                {result.search_status && Object.keys(result.search_status).length > 0 && (
                  <div className="liquid-glass rounded-2xl p-5">
                    <p className="text-xs font-semibold uppercase tracking-wider text-mist mb-3">Research status</p>
                    <div className="space-y-2.5 text-xs">
                      {Object.entries(result.search_status).map(([key, status]) => (
                        <div key={key} className="flex items-center justify-between gap-2">
                          <span className="text-chalk/90">{SEARCH_LABELS[key] ?? key}</span>
                          <span className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border ${status === "completed" ? "bg-seaglass/15 border-seaglass/30 text-seaglass" : status === "failed" ? "bg-red-500/15 border-red-400/30 text-red-200" : status === "skipped" ? "bg-white/5 border-white/10 text-mist" : "bg-amber-500/15 border-amber-400/30 text-amber-200"}`}>
                            {SEARCH_STATUS_LABELS[status] ?? status}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {result.search_notes && result.search_notes.length > 0 && (
                  <div className="liquid-glass rounded-2xl p-5">
                    <p className="text-xs font-semibold uppercase tracking-wider text-mist mb-2">Research notes</p>
                    <ul className="space-y-2 text-xs text-chalk/90 leading-relaxed list-disc pl-4">
                      {result.search_notes.map((note, index) => <li key={`${note}-${index}`}>{note}</li>)}
                    </ul>
                  </div>
                )}

                {job && result && (result.flight_offers?.length || result.hotel_offers?.length) ? (
                  <BookingPanel
                    sessionId={job.id}
                    flightOffers={result.flight_offers ?? []}
                    hotelOffers={result.hotel_offers ?? []}
                  />
                ) : null}

                {usage && <UsageCard usage={usage} />}
              </aside>
            </div>
          </div>
        )}
      </div>

      <footer className="border-t border-white/10 bg-obsidian/60 backdrop-blur-md mt-auto">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-2 text-xs text-mist">
          <p>&copy; 2027 TravelDesk. All rights reserved.</p>
          <p>Prices and availability are indicative; confirm before booking.</p>
        </div>
      </footer>
    </main>
  );
}
