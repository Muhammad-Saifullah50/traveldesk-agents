"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import Link from "next/link";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { useAuth } from "@clerk/nextjs";
import { AccountControls } from "@/components/AccountControls";
import { BookingPanel } from "@/components/BookingPanel";

const MAX_QUERY_LENGTH = 2_000;
const POLL_INTERVAL_MS = 1_000;
const UNEXPECTED_RESPONSE =
  "The planning service returned an unexpected response. Please try again.";
const GENERIC_FAILURE =
  "Travel planning failed because an upstream service was unavailable.";
const EXAMPLE_REQUEST =
  "Plan a 5-day food and culture trip to Lisbon in September for two people, with a mid-range budget. We love local markets, architecture, and easy day trips.";

const DEMO_PROMPTS = [
  {
    label: "Ambiguous (asks questions)",
    prompt:
      "I want to plan a trip to Japan next spring for about a week. Keep it nice but not too expensive. I like food and culture.",
  },
  {
    label: "Full dates (flights+hotels+report)",
    prompt:
      "Plan a trip from Karachi to Istanbul from 2026-11-10 to 2026-11-16 for 2 adults, mid-range budget. Interests: history, food, and waterfront neighborhoods. Include flights, hotels, top attractions, and local logistics/weather. Draft a complete day-by-day travel brief with price estimates and booking-ready options.",
  },
  {
    label: "No flights (hotels+local plan)",
    prompt:
      "My flights are already booked. Plan a 4-day Dubai trip from 2026-12-03 to 2026-12-07, luxury budget, interests: shopping, beaches, and modern architecture. Include hotel options, attractions, local transport/weather tips, and a polished itinerary.",
  },
];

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

type ClarificationQuestion = {
  id: string;
  prompt: string;
  options: string[];
};

type ClarificationAnswer = {
  question_id: string;
  answer: string;
  skipped: boolean;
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
type StepStatus =
  | "pending"
  | "running"
  | "needs_input"
  | "completed"
  | "skipped"
  | "failed";

type PlanStep = {
  key: string;
  label: string;
  status: StepStatus;
  detail: string | null;
};

type PlanJob = {
  id: string;
  status: JobStatus;
  steps: PlanStep[];
  questions?: ClarificationQuestion[];
  result: PlanResponse | null;
  usage?: UsageSummary | null;
  error: string | null;
  created_at?: string;
  updated_at?: string;
};

type Quota = {
  limit: number;
  used: number;
  remaining: number;
  reset_at: string;
};

type TripSummary = {
  id: string;
  query: string;
  origin: string;
  destination: string;
  dates: string;
  created_at: string;
  total_tokens: number;
  cost_usd: number | null;
};

function isUsageSummary(value: unknown): value is UsageSummary {
  if (!value || typeof value !== "object") return false;
  const usage = value as Partial<UsageSummary>;
  return (
    typeof usage.requests === "number" &&
    typeof usage.priced_requests === "number" &&
    typeof usage.input_tokens === "number" &&
    typeof usage.output_tokens === "number" &&
    typeof usage.total_tokens === "number" &&
    typeof usage.cached_tokens === "number" &&
    typeof usage.reasoning_tokens === "number" &&
    (usage.cost_usd === null || typeof usage.cost_usd === "number") &&
    (usage.cost_source === null || usage.cost_source === "openrouter") &&
    Array.isArray(usage.by_agent)
  );
}

function isClarificationQuestion(value: unknown): value is ClarificationQuestion {
  if (!value || typeof value !== "object") return false;
  const question = value as Partial<ClarificationQuestion>;
  return (
    typeof question.id === "string" &&
    question.id.length > 0 &&
    typeof question.prompt === "string" &&
    question.prompt.length > 0 &&
    Array.isArray(question.options) &&
    question.options.every((option) => typeof option === "string")
  );
}

function isPlanResponse(value: unknown): value is PlanResponse {
  if (!value || typeof value !== "object") return false;
  const response = value as Partial<PlanResponse>;
  const spec = response.spec;

  return (
    response.status === "success" &&
    typeof response.itinerary_markdown === "string" &&
    (response.usage === null ||
      response.usage === undefined ||
      isUsageSummary(response.usage)) &&
    !!spec &&
    typeof spec.origin === "string" &&
    typeof spec.destination === "string" &&
    typeof spec.dates === "string" &&
    ["budget", "mid-range", "luxury"].includes(spec.budget_tier ?? "") &&
    Array.isArray(spec.interests) &&
    spec.interests.every((interest) => typeof interest === "string") &&
    Array.isArray(spec.search_plan) &&
    spec.search_plan.every((search) => typeof search === "string")
  );
}

function isPlanStep(value: unknown): value is PlanStep {
  if (!value || typeof value !== "object") return false;
  const step = value as Partial<PlanStep>;
  return (
    typeof step.key === "string" &&
    typeof step.label === "string" &&
    [
      "pending",
      "running",
      "needs_input",
      "completed",
      "skipped",
      "failed",
    ].includes(step.status ?? "") &&
    (step.detail === null ||
      step.detail === undefined ||
      typeof step.detail === "string")
  );
}

function isPlanJob(value: unknown): value is PlanJob {
  if (!value || typeof value !== "object") return false;
  const job = value as Partial<PlanJob>;
  return (
    typeof job.id === "string" &&
    job.id.length > 0 &&
    ["pending", "running", "needs_input", "succeeded", "failed"].includes(
      job.status ?? "",
    ) &&
    Array.isArray(job.steps) &&
    job.steps.every(isPlanStep) &&
    (job.questions === undefined ||
      (Array.isArray(job.questions) &&
        job.questions.every(isClarificationQuestion))) &&
    (job.result === null ||
      job.result === undefined ||
      isPlanResponse(job.result)) &&
    (job.usage === null ||
      job.usage === undefined ||
      isUsageSummary(job.usage)) &&
    (job.error === null ||
      job.error === undefined ||
      typeof job.error === "string")
  );
}

function isQuota(value: unknown): value is Quota {
  if (!value || typeof value !== "object") return false;
  const quota = value as Partial<Quota>;
  return (
    typeof quota.limit === "number" &&
    typeof quota.used === "number" &&
    typeof quota.remaining === "number" &&
    typeof quota.reset_at === "string"
  );
}

function isTripSummary(value: unknown): value is TripSummary {
  if (!value || typeof value !== "object") return false;
  const trip = value as Partial<TripSummary>;
  return (
    typeof trip.id === "string" &&
    typeof trip.query === "string" &&
    typeof trip.origin === "string" &&
    typeof trip.destination === "string" &&
    typeof trip.dates === "string" &&
    typeof trip.created_at === "string" &&
    typeof trip.total_tokens === "number" &&
    (trip.cost_usd === null || typeof trip.cost_usd === "number")
  );
}

function getErrorMessage(payload: unknown, fallback: string) {
  if (
    payload &&
    typeof payload === "object" &&
    "detail" in payload &&
    typeof payload.detail === "string"
  ) {
    return payload.detail.slice(0, 300);
  }
  return fallback;
}

function apiBaseUrl() {
  return (process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000").replace(
    /\/+$/,
    "",
  );
}

function sleep(ms: number) {
  return new Promise<void>((resolve) => setTimeout(resolve, ms));
}

function formatCost(cost: number | null) {
  if (cost === null) return "Unavailable";
  if (cost === 0) return "$0.00";
  if (cost < 0.01) {
    return `$${cost.toFixed(6).replace(/0+$/, "").replace(/\.$/, "")}`;
  }
  return `$${cost.toFixed(4)}`;
}

function formatResetTime(value: string) {
  const reset = new Date(value);
  if (Number.isNaN(reset.getTime())) return null;
  return `${reset.toISOString().slice(11, 16)} UTC`;
}

type TokenGetter = (options?: { skipCache?: boolean }) => Promise<string | null>;

async function fetchSideData(getToken: TokenGetter): Promise<{
  quota: Quota | null;
  trips: TripSummary[] | null;
}> {
  const token = await getToken();
  if (!token) return { quota: null, trips: null };
  const baseUrl = apiBaseUrl();
  const headers = { Authorization: `Bearer ${token}` };
  const [quotaResult, tripsResult] = await Promise.allSettled([
    fetch(`${baseUrl}/plan/quota`, { headers }),
    fetch(`${baseUrl}/plan/trips`, { headers }),
  ]);

  let quota: Quota | null = null;
  if (quotaResult.status === "fulfilled" && quotaResult.value.ok) {
    const payload: unknown = await quotaResult.value.json().catch(() => null);
    if (isQuota(payload)) quota = payload;
  }

  let trips: TripSummary[] | null = null;
  if (tripsResult.status === "fulfilled" && tripsResult.value.ok) {
    const payload: unknown = await tripsResult.value.json().catch(() => null);
    if (Array.isArray(payload) && payload.every(isTripSummary)) {
      trips = payload;
    }
  }

  return { quota, trips };
}

function SpecItem({ label, value }: { label: string; value: string }) {
  return (
    <div className="spec-item">
      <dt>{label}</dt>
      <dd>{value}</dd>
    </div>
  );
}

function UsageCard({
  usage,
  title = "LLM usage",
}: {
  usage: UsageSummary;
  title?: string;
}) {
  const costAvailable = usage.cost_usd !== null;
  return (
    <div aria-label={title} className="usage-card">
      <div className="usage-header">
        <p className="spec-label">{title}</p>
        <span className="usage-source">Provider-reported</span>
      </div>
      <dl className="usage-stats">
        <div>
          <dt>Calls</dt>
          <dd>{usage.requests.toLocaleString()}</dd>
        </div>
        <div>
          <dt>Tokens</dt>
          <dd>{usage.total_tokens.toLocaleString()}</dd>
        </div>
        <div>
          <dt>Total cost</dt>
          <dd>{costAvailable ? formatCost(usage.cost_usd) : "Unavailable"}</dd>
        </div>
      </dl>
      {!costAvailable && (
        <p className="usage-note">
          OpenRouter did not report a cost for every call, so a total cost is not
          shown.
        </p>
      )}
      {usage.by_agent.length > 0 && (
        <ul className="usage-agents">
          {usage.by_agent.map((agent) => (
            <li key={`${agent.agent}-${agent.model}`}>
              <span className="usage-agent-name">{agent.agent}</span>
              <span className="usage-agent-detail">
                {agent.requests} {agent.requests === 1 ? "call" : "calls"} ·{" "}
                {agent.total_tokens.toLocaleString()} tokens ·{" "}
                {agent.cost_usd === null
                  ? "cost unavailable"
                  : formatCost(agent.cost_usd)}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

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

function StepIcon({ status }: { status: StepStatus }) {
  if (status === "completed") return <span aria-hidden="true">✓</span>;
  if (status === "failed") return <span aria-hidden="true">!</span>;
  if (status === "skipped") return <span aria-hidden="true">–</span>;
  if (status === "needs_input") return <span aria-hidden="true">?</span>;
  if (status === "running")
    return <span aria-hidden="true" className="step-spinner" />;
  return <span aria-hidden="true" className="step-idle-dot" />;
}

export function TripPlanner() {
  const { getToken } = useAuth();
  const [query, setQuery] = useState("");

  useEffect(() => {
    if (typeof window === "undefined") return;
    const q = new URLSearchParams(window.location.search).get("q");
    if (q && q.trim()) setQuery(q.trim().slice(0, MAX_QUERY_LENGTH));
  }, []);
  const [job, setJob] = useState<PlanJob | null>(null);
  const [result, setResult] = useState<PlanResponse | null>(null);
  const [error, setError] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [quota, setQuota] = useState<Quota | null>(null);
  const [trips, setTrips] = useState<TripSummary[]>([]);
  const [historyLoaded, setHistoryLoaded] = useState(false);
  const [questionAnswers, setQuestionAnswers] = useState<Record<string, string>>(
    {},
  );
  const [skippedQuestions, setSkippedQuestions] = useState<
    Record<string, boolean>
  >({});
  const [clarificationError, setClarificationError] = useState("");
  const runIdRef = useRef(0);

  useEffect(() => {
    return () => {
      runIdRef.current += 1;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;

    async function loadInitialHistory() {
      const data = await fetchSideData(getToken);
      if (cancelled) return;
      if (data.quota) setQuota(data.quota);
      if (data.trips) setTrips(data.trips);
      if (data.quota || data.trips) setHistoryLoaded(true);
    }

    void loadInitialHistory();
    return () => {
      cancelled = true;
    };
  }, [getToken]);

  useEffect(() => {
    if (!isSubmitting) return;
    const startedAt = Date.now();
    const timer = window.setInterval(() => {
      setElapsedSeconds(Math.floor((Date.now() - startedAt) / 1000));
    }, 1_000);
    return () => window.clearInterval(timer);
  }, [isSubmitting]);

  async function refreshSideData() {
    const data = await fetchSideData(getToken);
    if (data.quota) setQuota(data.quota);
    if (data.trips) {
      setTrips(data.trips);
      setHistoryLoaded(true);
    }
  }

  async function continueJob(initialJob: PlanJob, runId: number) {
    const baseUrl = apiBaseUrl();
    let current = initialJob;

    while (current.status === "pending" || current.status === "running") {
      await sleep(POLL_INTERVAL_MS);
      if (runId !== runIdRef.current) return;
      const token = await getToken();
      if (!token) {
        throw new Error("Your session has expired. Sign in again to continue.");
      }
      const pollResponse = await fetch(`${baseUrl}/plan/jobs/${current.id}`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      const pollPayload: unknown = await pollResponse.json().catch(() => null);
      if (!pollResponse.ok) {
        if (pollResponse.status === 401) {
          const freshToken = await getToken({ skipCache: true });
          if (freshToken) {
            const retry = await fetch(`${baseUrl}/plan/jobs/${current.id}`, {
              headers: { Authorization: `Bearer ${freshToken}` },
            });
            const retryPayload: unknown = await retry.json().catch(() => null);
            if (retry.ok && isPlanJob(retryPayload)) {
              if (runId !== runIdRef.current) return;
              current = retryPayload;
              setJob(current);
              continue;
            }
          }
          throw new Error("Your session has expired. Sign in again to continue.");
        }
        throw new Error(
          getErrorMessage(
            pollPayload,
            `We lost track of your plan (error ${pollResponse.status}). Please try again.`,
          ),
        );
      }
      if (!isPlanJob(pollPayload)) {
        throw new Error(UNEXPECTED_RESPONSE);
      }
      if (runId !== runIdRef.current) return;
      current = pollPayload;
      setJob(current);
    }

    if (current.status === "needs_input") {
      setQuestionAnswers({});
      setSkippedQuestions({});
      setClarificationError("");
      return;
    }
    if (current.status === "failed") {
      throw new Error(current.error || GENERIC_FAILURE);
    }
    if (!current.result || !isPlanResponse(current.result)) {
      throw new Error(UNEXPECTED_RESPONSE);
    }
    setResult({
      ...current.result,
      usage: current.result.usage ?? current.usage ?? null,
    });
    void refreshSideData();
  }

  async function submitRequest(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (isSubmitting || job?.status === "needs_input") return;
    const trimmedQuery = query.trim();
    setError("");

    if (!trimmedQuery) {
      setError("Tell us a little about the trip you have in mind.");
      return;
    }
    if (trimmedQuery.length > MAX_QUERY_LENGTH) {
      setError(
        `Keep your request under ${MAX_QUERY_LENGTH.toLocaleString()} characters.`,
      );
      return;
    }

    const runId = runIdRef.current + 1;
    runIdRef.current = runId;
    setElapsedSeconds(0);
    setIsSubmitting(true);
    setResult(null);
    setJob(null);
    setQuestionAnswers({});
    setSkippedQuestions({});
    setClarificationError("");

    try {
      const token = await getToken();
      if (!token) {
        throw new Error("Your session has expired. Sign in again to continue.");
      }

      const baseUrl = apiBaseUrl();
      const startResponse = await fetch(`${baseUrl}/plan/jobs`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ query: trimmedQuery }),
      });
      const startPayload: unknown = await startResponse.json().catch(() => null);
      if (!startResponse.ok) {
        if (startResponse.status === 429) {
          void refreshSideData();
        }
        if (startResponse.status === 401) {
          const freshToken = await getToken({ skipCache: true });
          if (freshToken) {
            const retry = await fetch(`${baseUrl}/plan/jobs`, {
              method: "POST",
              headers: {
                Authorization: `Bearer ${freshToken}`,
                "Content-Type": "application/json",
              },
              body: JSON.stringify({ query: trimmedQuery }),
            });
            const retryPayload: unknown = await retry.json().catch(() => null);
            if (retry.ok && isPlanJob(retryPayload)) {
              if (runId !== runIdRef.current) return;
              setQuota((current) =>
                current
                  ? {
                      ...current,
                      used: Math.min(current.limit, current.used + 1),
                      remaining: Math.max(current.limit - current.used - 1, 0),
                    }
                  : current,
              );
              setJob(retryPayload);
              await continueJob(retryPayload, runId);
              return;
            }
            if (!retry.ok) {
              throw new Error(
                getErrorMessage(
                  retryPayload,
                  `We couldn't start your plan (error ${retry.status}). Please try again.`,
                ),
              );
            }
          }
          throw new Error("Your session has expired. Sign in again to continue.");
        }
        throw new Error(
          getErrorMessage(
            startPayload,
            `We couldn't start your plan (error ${startResponse.status}). Please try again.`,
          ),
        );
      }
      if (!isPlanJob(startPayload)) {
        throw new Error(UNEXPECTED_RESPONSE);
      }
      if (runId !== runIdRef.current) return;

      setQuota((current) =>
        current
          ? {
              ...current,
              used: Math.min(current.limit, current.used + 1),
              remaining: Math.max(current.limit - current.used - 1, 0),
            }
          : current,
      );

      let current = startPayload;
      setJob(current);
      await continueJob(current, runId);
    } catch (requestError) {
      if (runId === runIdRef.current) {
        setError(
          requestError instanceof Error
            ? requestError.message
            : "Something went wrong. Check your connection and try again.",
        );
      }
    } finally {
      if (runId === runIdRef.current) {
        setIsSubmitting(false);
      }
    }
  }

  async function submitClarification() {
    const current = job;
    if (!current || current.status !== "needs_input" || isSubmitting) return;
    const pendingQuestions = current.questions ?? [];
    const answers: ClarificationAnswer[] = [];
    for (const question of pendingQuestions) {
      const skipped = Boolean(skippedQuestions[question.id]);
      const answer = (questionAnswers[question.id] ?? "").trim();
      const looksLikeTypePrompt =
        /\b(i'?ll type|i will type|i'?ll give|type them|enter dates)\b/i.test(answer);
      if (!skipped && !answer) {
        setClarificationError(
          "Answer each question or choose Use best judgment before continuing.",
        );
        return;
      }
      if (!skipped && looksLikeTypePrompt) {
        setClarificationError(
          "Please type your answer in the text box (the selected option is just a prompt).",
        );
        return;
      }
      answers.push({
        question_id: question.id,
        answer: skipped ? "" : answer,
        skipped,
      });
    }
    if (answers.length === 0) return;

    setClarificationError("");
    setError("");
    const runId = runIdRef.current;
    setIsSubmitting(true);
    try {
      const token = await getToken();
      if (!token) {
        throw new Error("Your session has expired. Sign in again to continue.");
      }
      const baseUrl = apiBaseUrl();
      const postAnswers = async (authToken: string) =>
        fetch(`${baseUrl}/plan/jobs/${current.id}/answers`, {
          method: "POST",
          headers: {
            Authorization: `Bearer ${authToken}`,
            "Content-Type": "application/json",
          },
          body: JSON.stringify({ answers }),
        });
      let response = await postAnswers(token);
      let payload: unknown = await response.json().catch(() => null);
      if (!response.ok && response.status === 401) {
        const freshToken = await getToken({ skipCache: true });
        if (freshToken) {
          response = await postAnswers(freshToken);
          payload = await response.json().catch(() => null);
        }
      }
      if (!response.ok) {
        const message = getErrorMessage(
          payload,
          response.status === 401
            ? "Your session has expired. Sign in again to continue."
            : `We couldn't continue your plan (error ${response.status}). Please try again.`,
        );
        if (response.status === 404 || response.status === 409) {
          setJob({ ...current, status: "failed", questions: [], error: message });
          setError(message);
        } else {
          setClarificationError(message);
        }
        return;
      }
      if (!isPlanJob(payload)) {
        throw new Error(UNEXPECTED_RESPONSE);
      }
      if (runId !== runIdRef.current) return;
      setQuestionAnswers({});
      setSkippedQuestions({});
      setJob(payload);
      await continueJob(payload, runId);
    } catch (requestError) {
      if (runId === runIdRef.current) {
        const message =
          requestError instanceof Error
            ? requestError.message
            : "Something went wrong. Check your connection and try again.";
        if (job?.status === "needs_input") {
          setClarificationError(message);
        } else {
          setError(message);
        }
      }
    } finally {
      if (runId === runIdRef.current) {
        setIsSubmitting(false);
      }
    }
  }


  function startOver() {
    runIdRef.current += 1;
    setResult(null);
    setJob(null);
    setError("");
    setQuery("");
    setQuestionAnswers({});
    setSkippedQuestions({});
    setClarificationError("");
    setIsSubmitting(false);
  }

  function chooseOption(questionId: string, option: string) {
    setQuestionAnswers((current) => ({ ...current, [questionId]: option }));
    setSkippedQuestions((current) => ({ ...current, [questionId]: false }));
    setClarificationError("");
  }

  function toggleSkipped(questionId: string) {
    setSkippedQuestions((current) => ({
      ...current,
      [questionId]: !current[questionId],
    }));
    setClarificationError("");
  }

  const activeStep = job?.steps.find((step) => step.status === "running");
  const finishedSteps =
    job?.steps.filter(
      (step) => step.status === "completed" || step.status === "skipped",
    ).length ?? 0;
  const totalSteps = job?.steps.length || 7;
  const progressPercent = job
    ? Math.round((finishedSteps / totalSteps) * 100)
    : 0;
  const isAwaitingAnswers = job?.status === "needs_input";
  const activeUsage = job?.usage && !result ? job.usage : null;
  const resetTime = quota ? formatResetTime(quota.reset_at) : null;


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
              <span className="text-[11px] uppercase tracking-widest text-mist font-medium hidden sm:block mt-0.5">Trip Planner</span>
            </div>
          </Link>
          <nav aria-label="Main navigation" className="hidden md:flex items-center gap-7 text-sm font-medium text-mist">
            <Link href="/" className="hover:text-chalk transition-colors">Home</Link>
            <Link href="/plan" className="text-chalk transition-colors" aria-current="page">Trip planner</Link>
          </nav>
          <AccountControls />
        </div>
      </header>

      <div className="flex-1 max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-10 lg:py-12 w-full">
        <div className="flex flex-col md:flex-row md:items-end justify-between gap-4 border-b border-white/10 pb-6 mb-8">
          <div>
            <p className="text-xs font-semibold uppercase tracking-widest text-copper mb-1.5">Trip planner workspace</p>
            <h1 className="font-serif text-3xl sm:text-4xl font-semibold text-chalk">Where are we going next?</h1>
            <p className="text-sm text-mist mt-1.5">Tip: Including exact travel dates improves live flight and hotel searches.</p>
          </div>
          <div className="flex items-center gap-3">
            <div className="px-3.5 py-2 rounded-full bg-seaglass/15 border border-seaglass/30 text-xs font-semibold text-chalk flex items-center gap-2" aria-live="polite">
              <span className="w-2 h-2 rounded-full bg-seaglass"></span>
              <span>
                {quota ? `${quota.remaining} of ${quota.limit} plans remaining today${resetTime ? ` · Resets ${resetTime}` : ""}` : "5 plans per day · Resets 00:00 UTC"}
              </span>
            </div>
          </div>
        </div>

        <div className="grid lg:grid-cols-12 gap-8 items-start">
          <div className="lg:col-span-5 space-y-6">
            <div className="liquid-glass rounded-2xl p-6">
              <form aria-busy={isSubmitting} onSubmit={submitRequest}>
                <div className="flex items-center justify-between mb-2">
                  <label htmlFor="trip-request" className="text-sm font-semibold text-chalk">Your travel idea</label>
                  <span id="request-count" className="text-xs text-mist">{query.length.toLocaleString()} / {MAX_QUERY_LENGTH.toLocaleString()}</span>
                </div>
                <p className="text-xs text-mist mb-3">Describe your trip. Include exact dates (for example, 2027-09-12 to 2027-09-17) if you want live flight and hotel searches.</p>
                <textarea
                  id="trip-request"
                  rows={5}
                  maxLength={MAX_QUERY_LENGTH}
                  aria-describedby={error ? "request-error request-count" : "request-count"}
                  aria-invalid={Boolean(error)}
                  autoComplete="off"
                  onChange={(event) => { setQuery(event.target.value); if (error) setError(""); }}
                  placeholder="Example: 5 days in Kyoto from London, Oct 14–19. Mid-range budget. We love quiet temples, morning coffee, and great ramen..."
                  value={query}
                  className="w-full rounded-xl glass-input px-4 py-3 text-sm resize-y"
                />
                <div className="mt-2 flex items-center justify-between gap-3">
                  <button
                    type="button"
                    className="text-xs text-copper hover:underline underline-offset-2"
                    onClick={() => {
                      setQuery(EXAMPLE_REQUEST);
                      setError("");
                    }}
                  >
                    Try an example ↗
                  </button>
                </div>

                {error && (
                  <p className="text-xs text-red-200 bg-red-500/15 border border-red-400/30 rounded-lg px-3 py-2 mt-3" id="request-error" role="alert">
                    {error}
                  </p>
                )}

                {quota && (
                  <p className="mt-3 text-xs text-mist" aria-live="polite">
                    {quota.remaining} of {quota.limit} plans left today{quota.remaining === 0 && resetTime ? ` · resets ${resetTime}` : ""}
                  </p>
                )}

                <div className="mt-4">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-mist mb-2">Example starters</p>
                  <div className="flex flex-wrap gap-1.5">
                    {[
                      ["Kyoto autumn", "5 days in Kyoto from London, Oct 14–19, mid-range budget, quiet temples & ramen"],
                      ["Lisbon weekend", "Long weekend in Lisbon from Dublin, Nov 6–9, boutique hotel & coastal dining"],
                      ["Scottish Highlands", "4-day Scottish Highlands scenic drive from Edinburgh, cozy inns & castles"],
                    ].map(([label, value]) => (
                      <button key={label} type="button" onClick={() => { setQuery(value); setError(""); }} className="text-xs bg-white/5 hover:bg-seaglass/20 border border-white/10 text-chalk/90 px-2.5 py-1 rounded-full transition-colors focus-ring">
                        {label}
                      </button>
                    ))}
                  </div>
                </div>

                <button
                  id="submit-plan-btn"
                  className="mt-5 w-full bg-copper hover:bg-copperdark disabled:opacity-50 text-white font-semibold py-3 rounded-full shadow-lg shadow-copper/20 transition-all flex items-center justify-center gap-2 focus-ring"
                  disabled={isSubmitting || isAwaitingAnswers}
                  type="submit"
                >
                  {isSubmitting ? (<><span aria-hidden="true" className="step-spinner" />Planning your trip…</>) : isAwaitingAnswers ? "Waiting for your answers" : "Build my trip plan"}
                </button>
                <span aria-live="polite" className="sr-only" role="status">
                  {isSubmitting ? (activeStep ? `${activeStep.label}. ${activeStep.detail ?? ""}` : "Starting your trip plan.") : ""}
                </span>
                <p className="text-[11px] text-mist mt-3 leading-relaxed">
                  Saved to your account &bull; Counts as 1 daily plan. Answering clarification questions does <strong className="text-chalk">not</strong> use an extra plan.
                </p>
              </form>
            </div>

            <div className="liquid-glass rounded-2xl p-6">
              <div className="flex items-center justify-between mb-4">
                <h2 className="font-serif text-lg font-semibold text-chalk">Recent trips</h2>
                <span className="text-xs text-mist">Click to open</span>
              </div>
              {!historyLoaded && <p className="text-sm text-mist">Sign in to see your saved trip plans.</p>}
              {historyLoaded && trips.length === 0 && <p className="text-sm text-mist">No saved trips yet. Your next completed plan will appear here.</p>}
              {historyLoaded && trips.length > 0 && (
                <div className="space-y-2.5">
                  {trips.map((trip) => (
                    <Link
                      key={trip.id}
                      href={`/plan/${encodeURIComponent(trip.id)}`}
                      className="block w-full text-left p-3 rounded-xl bg-white/5 border border-white/10 hover:bg-white/10 hover:border-seaglass/40 transition-all group focus-ring"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-sm font-semibold text-chalk group-hover:text-seaglass transition-colors truncate">{trip.origin} → {trip.destination}</span>
                        <span className="text-[10px] text-mist shrink-0">{new Date(trip.created_at).toLocaleDateString()}</span>
                      </div>
                      <p className="text-xs text-mist mt-0.5 truncate">{trip.dates} · {trip.total_tokens.toLocaleString()} tokens{trip.cost_usd !== null ? ` · ${formatCost(trip.cost_usd)}` : ""}</p>
                      <p className="text-[11px] text-copper mt-1.5">Open trip →</p>
                    </Link>
                  ))}
                </div>
              )}
            </div>
          </div>

          <div className="lg:col-span-7 space-y-6">
            {!job && !isSubmitting && !result && (
              <div className="liquid-glass border-dashed border-white/15 rounded-2xl p-10 text-center">
                <div className="w-12 h-12 rounded-full bg-white/5 border border-white/10 text-seaglass flex items-center justify-center mx-auto mb-4">
                  <svg className="w-6 h-6" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true"><circle cx="12" cy="12" r="10"/><polygon points="16.24 7.76 14.12 14.12 7.76 16.24 9.88 9.88 16.24 7.76"/></svg>
                </div>
                <h3 className="font-serif text-2xl font-semibold text-chalk mb-2">Your itinerary desk is ready</h3>
                <p className="text-sm text-mist max-w-md mx-auto">Enter a trip request on the left to watch our 7-step research pipeline live—or click a saved trip in your history to explore a completed brief.</p>
              </div>
            )}

            {(isSubmitting || (job && !result && job.status !== "needs_input")) && (
              <div className="liquid-glass rounded-2xl p-6 sm:p-7 animate-fade-up">
                <div className="flex items-center justify-between gap-4 mb-4">
                  <div>
                    <p className="text-xs font-semibold uppercase tracking-widest text-copper">Live planning job</p>
                    <h3 className="font-serif text-2xl font-semibold text-chalk">Building your travel brief...</h3>
                  </div>
                  <span className="text-xs font-mono text-chalk bg-white/10 border border-white/10 px-2.5 py-1 rounded-full">{String(Math.floor(elapsedSeconds/60)).padStart(2,"0")}:{String(elapsedSeconds%60).padStart(2,"0")}</span>
                </div>
                <div className="w-full h-2 bg-white/10 rounded-full overflow-hidden mb-2" aria-label="Planning progress" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={progressPercent}>
                  <div className="h-full bg-gradient-to-r from-seaglass to-copper transition-all duration-500" style={{ width: `${Math.max(progressPercent, job ? 4 : 2)}%` }} />
                </div>
                <p className="text-xs text-mist mb-6">{activeStep ? `${activeStep.label}${activeStep.detail ? ` — ${activeStep.detail}` : ""}` : "Initializing research pipeline..."}</p>
                <div className="space-y-2.5">
                  {(job?.steps ?? []).map((step) => (
                    <div key={step.key} className={`flex items-start gap-3 p-3 rounded-xl border ${step.status === "running" ? "bg-seaglass/10 border-seaglass/30" : step.status === "completed" ? "bg-white/[0.03] border-white/10" : step.status === "failed" ? "bg-red-500/10 border-red-400/30" : step.status === "needs_input" ? "bg-amber-500/10 border-amber-400/30" : "bg-transparent border-white/5"}`}>
                      <span className={`mt-0.5 w-6 h-6 rounded-full flex items-center justify-center text-xs font-semibold shrink-0 ${step.status === "completed" ? "bg-seaglass/20 text-seaglass border border-seaglass/30" : step.status === "running" ? "bg-copper/20 text-copper border border-copper/30" : step.status === "failed" ? "bg-red-500/20 text-red-300 border border-red-400/30" : step.status === "needs_input" ? "bg-amber-500/20 text-amber-200 border border-amber-400/30" : "bg-white/5 text-mist border border-white/10"}`}>
                        <StepIcon status={step.status} />
                      </span>
                      <div className="min-w-0 flex-1">
                        <p className={`text-sm font-medium ${step.status === "pending" ? "text-mist" : "text-chalk"}`}>{step.label}</p>
                        {step.detail && <p className="text-xs text-mist mt-0.5">{step.detail}</p>}
                      </div>
                      <span className="ml-auto text-[11px] text-mist capitalize shrink-0">{step.status.replace("_", " ")}</span>
                    </div>
                  ))}
                  {!job && isSubmitting && (
                    <div className="flex items-start gap-3 p-3 rounded-xl border bg-seaglass/10 border-seaglass/30">
                      <span className="mt-0.5 w-6 h-6 rounded-full flex items-center justify-center text-xs font-semibold shrink-0 bg-copper/20 text-copper border border-copper/30"><span aria-hidden="true" className="step-spinner" /></span>
                      <div className="min-w-0"><p className="text-sm font-medium text-chalk">Starting your planning job…</p></div>
                    </div>
                  )}
                </div>
                {activeUsage && <div className="mt-6"><UsageCard usage={activeUsage} title="Live usage" /></div>}
              </div>
            )}

            {isAwaitingAnswers && job && (
              <div className="liquid-glass-strong border-copper/40 rounded-2xl p-6 sm:p-7 animate-fade-up" aria-labelledby="clarification-title" role="group">
                <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
                  <div>
                    <span className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider bg-amber-500/20 border border-amber-400/30 text-amber-200 px-2.5 py-0.5 rounded-full mb-2">Needs input</span>
                    <h3 id="clarification-title" className="font-serif text-2xl font-semibold text-chalk">A few quick questions to sharpen your brief</h3>
                  </div>
                  <span className="text-xs font-medium text-seaglass bg-seaglass/15 border border-seaglass/30 px-3 py-1 rounded-full">No extra daily plan used</span>
                </div>
                <p className="text-sm text-mist mb-4">We only ask when the answer changes your plan. Skip any question you don&apos;t have a preference on.</p>

                <div className="space-y-4">
                  {(job.questions ?? []).map((question, index) => (
                    <div className="bg-obsidian/60 border border-white/10 rounded-xl p-4" key={question.id}>
                      <div className="flex items-start justify-between gap-3 mb-2">
                        <label className="text-sm font-semibold text-chalk" htmlFor={`question-${question.id}`}>
                          <span className="text-copper mr-2">{index + 1}.</span>{question.prompt}
                        </label>
                        <label className="flex items-center gap-1.5 text-xs text-mist cursor-pointer shrink-0">
                          <input type="checkbox" checked={Boolean(skippedQuestions[question.id])} onChange={() => toggleSkipped(question.id)} className="accent-[#D47451]" />
                          Use best judgment
                        </label>
                      </div>
                      {question.options.length > 0 && (
                        <div className="flex flex-wrap gap-1.5 mb-2.5">
                          {question.options.map((option) => {
                            const selected = !skippedQuestions[question.id] && questionAnswers[question.id] === option;
                            return (
                              <button
                                key={option}
                                type="button"
                                aria-pressed={selected}
                                disabled={Boolean(skippedQuestions[question.id])}
                                onClick={() => chooseOption(question.id, option)}
                                className={`text-xs px-3 py-1.5 rounded-full border transition-colors focus-ring ${selected ? "bg-copper text-white border-copper" : "border-white/10 bg-white/5 hover:border-copper text-chalk disabled:opacity-50"}`}
                              >
                                {option}
                              </button>
                            );
                          })}
                        </div>
                      )}
                      <textarea
                        id={`question-${question.id}`}
                        disabled={Boolean(skippedQuestions[question.id])}
                        maxLength={1000}
                        onChange={(event) => {
                          const value = event.target.value;
                          setQuestionAnswers((current) => ({ ...current, [question.id]: value }));
                          setClarificationError("");
                        }}
                        placeholder={question.options.length > 0 ? "Or type your answer here..." : "Type your answer here..."}
                        value={skippedQuestions[question.id] ? "" : (questionAnswers[question.id] ?? "")}
                        className="w-full rounded-lg glass-input px-3 py-2 text-xs resize-y min-h-[56px] disabled:opacity-50"
                      />
                      {question.options.length > 0 && (
                        <p className="mt-1.5 text-[11px] text-mist">You can pick an option or type a specific answer.</p>
                      )}
                    </div>
                  ))}
                </div>

                {clarificationError && <p className="text-xs text-red-200 bg-red-500/15 border border-red-400/30 rounded-lg px-3 py-2 mt-4" role="alert">{clarificationError}</p>}

                <div className="mt-6 flex justify-end">
                  <button className="bg-copper hover:bg-copperdark disabled:opacity-50 text-white text-sm font-semibold px-6 py-2.5 rounded-full transition-colors focus-ring inline-flex items-center gap-2" disabled={isSubmitting} onClick={() => void submitClarification()} type="button">
                    {isSubmitting ? (<><span aria-hidden="true" className="step-spinner" />Continuing your plan…</>) : "Continue building brief"}
                  </button>
                </div>
              </div>
            )}

            {result && (
              <div className="space-y-6 animate-fade-up" aria-live="polite">
                <div className="liquid-glass-strong rounded-2xl p-6 flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-seaglass/30">
                  <div>
                    <p className="text-[11px] font-semibold uppercase tracking-widest text-seaglass">Your travel brief is ready</p>
                    <h2 id="results-title" className="font-serif text-2xl sm:text-3xl font-semibold text-chalk mt-0.5">A trip taking shape.</h2>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <button onClick={startOver} className="bg-white/10 hover:bg-white/15 border border-white/15 text-chalk text-xs font-semibold px-4 py-2.5 rounded-full transition-colors focus-ring" type="button">
                      Plan another trip
                    </button>
                  </div>
                </div>

                <div className="grid xl:grid-cols-12 gap-6 items-start">
                  <aside aria-label="Parsed trip details" className="xl:col-span-4 space-y-5">
                    <div className="liquid-glass rounded-2xl p-5">
                      <p className="text-xs font-semibold uppercase tracking-wider text-mist mb-3">Trip snapshot</p>
                      <dl className="space-y-2.5 text-xs">
                        <div className="flex justify-between gap-2"><dt className="text-mist">From</dt><dd className="font-semibold text-chalk text-right">{result.spec.origin}</dd></div>
                        <div className="flex justify-between gap-2"><dt className="text-mist">Going to</dt><dd className="font-semibold text-chalk text-right">{result.spec.destination}</dd></div>
                        <div className="flex justify-between gap-2"><dt className="text-mist">When</dt><dd className="font-semibold text-chalk text-right">{result.spec.dates}</dd></div>
                        <div className="flex justify-between gap-2"><dt className="text-mist">Budget</dt><dd className="font-semibold text-chalk text-right capitalize">{result.spec.budget_tier}</dd></div>
                      </dl>
                      {result.spec.interests.length > 0 && (
                        <div className="mt-4 pt-4 border-t border-white/10">
                          <p className="text-[11px] font-semibold uppercase tracking-wider text-mist mb-2">Your interests</p>
                          <div className="flex flex-wrap gap-1.5">
                            {result.spec.interests.map((interest, index) => (
                              <span className="px-2.5 py-1 rounded-full bg-white/5 border border-white/10 text-chalk/90 text-[11px]" key={`${interest}-${index}`}>{interest}</span>
                            ))}
                          </div>
                        </div>
                      )}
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

                    {job && (result.flight_offers?.length || result.hotel_offers?.length) ? (
                      <BookingPanel
                        sessionId={job.id}
                        flightOffers={result.flight_offers ?? []}
                        hotelOffers={result.hotel_offers ?? []}
                      />
                    ) : null}

                    {result.usage && <UsageCard usage={result.usage} />}
                  </aside>

                  <article aria-label="Travel brief" className="xl:col-span-8 liquid-glass rounded-2xl p-6 sm:p-8">
                    <div className="flex flex-wrap items-center justify-between gap-3 border-b border-white/10 pb-4 mb-2">
                      <p className="text-xs font-semibold uppercase tracking-widest text-copper">TravelDesk Concierge Brief</p>
                      <span className="text-[11px] text-mist">Confirm availability &amp; timings before booking</span>
                    </div>
                    {result.itinerary_markdown.trim() ? (
                      <div className="brief-prose">
                        <ReactMarkdown remarkPlugins={[remarkGfm]} skipHtml>{result.itinerary_markdown}</ReactMarkdown>
                      </div>
                    ) : (
                      <p className="text-sm text-mist py-8">No itinerary details were returned. You can try refining your request and planning again.</p>
                    )}
                    <p className="mt-6 pt-4 border-t border-white/10 text-xs text-mist">
                      Travel details can change. Confirm availability and timings with providers before booking.
                    </p>
                  </article>
                </div>
              </div>
            )}
          </div>
        </div>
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
