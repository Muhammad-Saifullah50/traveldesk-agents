"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import Link from "next/link";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { useAuth } from "@clerk/nextjs";
import { AccountControls } from "@/components/AccountControls";

const MAX_QUERY_LENGTH = 2_000;
const POLL_INTERVAL_MS = 1_000;
const UNEXPECTED_RESPONSE =
  "The planning service returned an unexpected response. Please try again.";
const GENERIC_FAILURE =
  "Travel planning failed because an upstream service was unavailable.";
const EXAMPLE_REQUEST =
  "Plan a 5-day food and culture trip to Lisbon in September for two people, with a mid-range budget. We love local markets, architecture, and easy day trips.";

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

type PlanResponse = {
  status: "success";
  spec: TripSpec;
  itinerary_markdown: string;
  search_status?: Record<string, string>;
  search_notes?: string[];
  usage?: UsageSummary | null;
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

async function fetchSideData(token: string): Promise<{
  quota: Quota | null;
  trips: TripSummary[] | null;
}> {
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
  const [job, setJob] = useState<PlanJob | null>(null);
  const [result, setResult] = useState<PlanResponse | null>(null);
  const [error, setError] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [quota, setQuota] = useState<Quota | null>(null);
  const [trips, setTrips] = useState<TripSummary[]>([]);
  const [historyLoaded, setHistoryLoaded] = useState(false);
  const [loadingTripId, setLoadingTripId] = useState<string | null>(null);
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
      let token: string | null = null;
      try {
        token = await getToken();
      } catch {
        token = null;
      }
      if (!token || cancelled) return;
      const data = await fetchSideData(token);
      if (cancelled) return;
      if (data.quota) setQuota(data.quota);
      if (data.trips) setTrips(data.trips);
      setHistoryLoaded(true);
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

  async function refreshSideData(token: string) {
    const data = await fetchSideData(token);
    if (data.quota) setQuota(data.quota);
    if (data.trips) {
      setTrips(data.trips);
      setHistoryLoaded(true);
    }
  }

  async function continueJob(
    initialJob: PlanJob,
    token: string,
    runId: number,
  ) {
    const baseUrl = apiBaseUrl();
    let current = initialJob;

    while (current.status === "pending" || current.status === "running") {
      await sleep(POLL_INTERVAL_MS);
      if (runId !== runIdRef.current) return;
      const pollResponse = await fetch(`${baseUrl}/plan/jobs/${current.id}`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      const pollPayload: unknown = await pollResponse.json().catch(() => null);
      if (!pollResponse.ok) {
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
    void refreshSideData(token);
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
          void refreshSideData(token);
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
      await continueJob(current, token, runId);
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
      if (!skipped && !answer) {
        setClarificationError(
          "Answer each question or choose Use best judgment before continuing.",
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
      const response = await fetch(
        `${baseUrl}/plan/jobs/${current.id}/answers`,
        {
          method: "POST",
          headers: {
            Authorization: `Bearer ${token}`,
            "Content-Type": "application/json",
          },
          body: JSON.stringify({ answers }),
        },
      );
      const payload: unknown = await response.json().catch(() => null);
      if (!response.ok) {
        const message = getErrorMessage(
          payload,
          `We couldn't continue your plan (error ${response.status}). Please try again.`,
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
      await continueJob(payload, token, runId);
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

  async function openTrip(tripId: string) {
    if (loadingTripId || isSubmitting || job?.status === "needs_input") return;
    setLoadingTripId(tripId);
    setError("");
    try {
      const token = await getToken();
      if (!token) {
        throw new Error("Your session has expired. Sign in again to continue.");
      }
      const response = await fetch(
        `${apiBaseUrl()}/plan/trips/${encodeURIComponent(tripId)}`,
        { headers: { Authorization: `Bearer ${token}` } },
      );
      const payload: unknown = await response.json().catch(() => null);
      if (!response.ok) {
        throw new Error(
          getErrorMessage(
            payload,
            `We couldn't load that trip (error ${response.status}). Please try again.`,
          ),
        );
      }
      if (!isPlanJob(payload) || !payload.result) {
        throw new Error(UNEXPECTED_RESPONSE);
      }
      runIdRef.current += 1;
      setQuestionAnswers({});
      setSkippedQuestions({});
      setClarificationError("");
      setJob(payload);
      setResult({
        ...payload.result,
        usage: payload.result.usage ?? payload.usage ?? null,
      });
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : "Something went wrong. Check your connection and try again.",
      );
    } finally {
      setLoadingTripId(null);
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
    <main className="app-shell">
      <header className="app-header">
        <Link aria-label="TravelDesk home" className="brand" href="/">
          <span aria-hidden="true" className="brand-mark">
            <svg viewBox="0 0 32 32" fill="none">
              <path
                d="M5 22.5 26.5 7l-6.1 19-4.1-7.1L5 22.5Z"
                stroke="currentColor"
                strokeLinejoin="round"
                strokeWidth="2"
              />
              <path
                d="m16.3 18.9 5.2-5.4"
                stroke="currentColor"
                strokeWidth="2"
              />
            </svg>
          </span>
          <span>traveldesk</span>
        </Link>
        <nav aria-label="Main navigation" className="app-nav">
          <Link className="app-nav-link" href="/">
            Home
          </Link>
          <Link
            aria-current="page"
            className="app-nav-link app-nav-link-active"
            href="/plan"
          >
            Trip planner
          </Link>
        </nav>
        <AccountControls />
      </header>

      <div className="app-body">
        <section className="planner-hero">
          <p className="eyebrow">
            <span className="eyebrow-dot" />
            AI travel planner
          </p>
          <h1>
            Shape your next trip,
            <br />
            <em>one step at a time.</em>
          </h1>
          <p>
            Share your idea. TravelDesk researches flights, stays, and local
            ideas in the background, then writes a practical day-by-day brief.
          </p>
        </section>

        <div className="workspace-grid">
          <section
            aria-labelledby="request-title"
            className="panel request-panel"
          >
            <div className="panel-heading">
              <p className="card-overline">
                <span className="step-pill">01</span>
                Trip details
              </p>
              <h2 id="request-title">Where are you dreaming of?</h2>
              <p className="request-hint">
                Include exact dates (for example, 2027-09-12 to 2027-09-17) if
                you want live flight and hotel searches.
              </p>
            </div>

            <form
              aria-busy={isSubmitting}
              onSubmit={submitRequest}
            >
              <label className="field-label" htmlFor="trip-request">
                Your travel idea
              </label>
              <textarea
                aria-describedby={
                  error ? "request-error request-count" : "request-count"
                }
                aria-invalid={Boolean(error)}
                autoComplete="off"
                id="trip-request"
                maxLength={MAX_QUERY_LENGTH}
                onChange={(event) => {
                  setQuery(event.target.value);
                  if (error) setError("");
                }}
                placeholder="A week in Japan this spring, mixing quiet gardens, great food, and a couple of days in the mountains…"
                value={query}
              />
              <div aria-live="polite" className="field-meta" id="request-count">
                <button
                  className="example-button"
                  onClick={() => {
                    setQuery(EXAMPLE_REQUEST);
                    setError("");
                  }}
                  type="button"
                >
                  Try an example <span aria-hidden="true">↗</span>
                </button>
                <span>
                  {query.length.toLocaleString()} /{" "}
                  {MAX_QUERY_LENGTH.toLocaleString()}
                </span>
              </div>

              {error && (
                <p className="form-error" id="request-error" role="alert">
                  <span aria-hidden="true">!</span>
                  {error}
                </p>
              )}

              {quota && (
                <p className="quota-indicator" aria-live="polite">
                  <span aria-hidden="true" className="quota-dot" />
                  {quota.remaining} of {quota.limit} plans left today
                  {quota.remaining === 0 && resetTime
                    ? ` · resets ${resetTime}`
                    : ""}
                </p>
              )}

              <button
                className="button button-dark submit-button"
                disabled={isSubmitting || isAwaitingAnswers}
                type="submit"
              >
                {isSubmitting ? (
                  <>
                    <span aria-hidden="true" className="button-spinner" />
                    Planning your trip…
                  </>
                ) : isAwaitingAnswers ? (
                  "Waiting for your answers"
                ) : (
                  <>
                    Build my trip plan <span aria-hidden="true">↗</span>
                  </>
                )}
              </button>
              <span aria-live="polite" className="sr-only" role="status">
                {isSubmitting
                  ? activeStep
                    ? `${activeStep.label}. ${activeStep.detail ?? ""}`
                    : "Starting your trip plan."
                  : ""}
              </span>
              <p aria-live="polite" className="privacy-note">
                <span aria-hidden="true">◇</span> Completed plans are saved to
                your account. Each accepted plan counts toward {quota?.limit ?? 10}{" "}
                plans per UTC day; clarification answers don&apos;t use another
                plan.
              </p>
            </form>
          </section>

          <section
            aria-labelledby="progress-title"
            className="panel progress-panel"
          >
            <div className="panel-heading">
              <p className="card-overline">
                <span className="step-pill">02</span>
                Live planning
              </p>
              <h2 id="progress-title">
                {result
                  ? "Your trip plan is ready."
                  : isAwaitingAnswers
                    ? "A quick detail will sharpen your plan."
                    : isSubmitting
                      ? "Building your trip plan."
                      : "Your plan takes shape here."}
              </h2>
              {isAwaitingAnswers ? (
                <p className="request-hint">
                  Answer the questions below, or skip any with “Use best
                  judgment”. Your plan continues without using another daily
                  plan.
                </p>
              ) : isSubmitting ? (
                <p className="request-hint">
                  {activeStep
                    ? `${activeStep.label}${activeStep.detail ? ` — ${activeStep.detail.toLowerCase()}` : ""}`
                    : "Starting your planning job…"}{" "}
                  <span className="elapsed-time">
                    {elapsedSeconds}s elapsed
                  </span>
                </p>
              ) : (
                <p className="request-hint">
                  {result
                    ? "Every step is complete. Your brief is below."
                    : "Submit a request and watch each research and writing step finish live."}
                </p>
              )}
            </div>

            {(isSubmitting || job) && (
              <div
                aria-label="Planning progress"
                aria-valuemax={100}
                aria-valuemin={0}
                aria-valuenow={progressPercent}
                className="progress-track"
                role="progressbar"
              >
                <span
                  className="progress-fill"
                  style={{ width: `${Math.max(progressPercent, 4)}%` }}
                />
              </div>
            )}

            <ol className="step-list">
              {(job?.steps ?? []).map((step) => (
                <li className={`step-item step-${step.status}`} key={step.key}>
                  <span className="step-marker">
                    <StepIcon status={step.status} />
                  </span>
                  <span className="step-copy">
                    <span className="step-label">{step.label}</span>
                    {step.detail && (
                      <span className="step-detail">{step.detail}</span>
                    )}
                  </span>
                  <span className="sr-only">{step.status}</span>
                </li>
              ))}
              {!job && isSubmitting && (
                <li className="step-item step-running">
                  <span className="step-marker">
                    <span aria-hidden="true" className="step-spinner" />
                  </span>
                  <span className="step-copy">
                    <span className="step-label">
                      Starting your planning job…
                    </span>
                  </span>
                </li>
              )}
              {!job && !isSubmitting && (
                <li className="step-empty">
                  <span aria-hidden="true" className="step-empty-icon">
                    ✳
                  </span>
                  <p>
                    Your progress will appear here step by step — no guessing
                    whether something is still working.
                  </p>
                </li>
              )}
            </ol>

            {isAwaitingAnswers && job && (
              <div
                aria-labelledby="clarification-title"
                className="clarification-card"
                role="group"
              >
                <div className="clarification-heading">
                  <p className="clarification-overline">Quick questions</p>
                  <h3 id="clarification-title">
                    Help us fill in the blanks.
                  </h3>
                  <p>
                    We only ask when the answer changes your plan. Skip any
                    question you don&apos;t have a preference on.
                  </p>
                </div>
                {(job.questions ?? []).map((question, index) => (
                  <fieldset className="question-item" key={question.id}>
                    <legend>
                      <span className="question-number">{index + 1}</span>
                      {question.prompt}
                    </legend>
                    {question.options.length > 0 && (
                      <div className="question-options">
                        {question.options.map((option) => {
                          const selected =
                            !skippedQuestions[question.id] &&
                            questionAnswers[question.id] === option;
                          return (
                            <button
                              aria-pressed={selected}
                              className={`option-chip${selected ? " option-chip-selected" : ""}`}
                              disabled={Boolean(skippedQuestions[question.id])}
                              key={option}
                              onClick={() => chooseOption(question.id, option)}
                              type="button"
                            >
                              {option}
                            </button>
                          );
                        })}
                      </div>
                    )}
                    <label className="sr-only" htmlFor={`question-${question.id}`}>
                      {question.prompt}
                    </label>
                    <textarea
                      disabled={Boolean(skippedQuestions[question.id])}
                      id={`question-${question.id}`}
                      maxLength={1_000}
                      onChange={(event) => {
                        const value = event.target.value;
                        setQuestionAnswers((current) => ({
                          ...current,
                          [question.id]: value,
                        }));
                        setClarificationError("");
                      }}
                      placeholder="Type your answer…"
                      value={
                        skippedQuestions[question.id]
                          ? ""
                          : (questionAnswers[question.id] ?? "")
                      }
                    />
                    <button
                      aria-pressed={Boolean(skippedQuestions[question.id])}
                      className={`button button-quiet skip-button${
                        skippedQuestions[question.id] ? " skip-button-active" : ""
                      }`}
                      onClick={() => toggleSkipped(question.id)}
                      type="button"
                    >
                      {skippedQuestions[question.id]
                        ? "Using best judgment ✓"
                        : "Use best judgment"}
                    </button>
                  </fieldset>
                ))}
                {clarificationError && (
                  <p className="clarification-error" role="alert">
                    {clarificationError}
                  </p>
                )}
                <button
                  className="button button-dark clarification-submit"
                  disabled={isSubmitting}
                  onClick={() => void submitClarification()}
                  type="button"
                >
                  {isSubmitting ? (
                    <>
                      <span aria-hidden="true" className="button-spinner" />
                      Continuing your plan…
                    </>
                  ) : (
                    <>
                      Continue planning <span aria-hidden="true">↗</span>
                    </>
                  )}
                </button>
              </div>
            )}

            {activeUsage && (
              <div className="live-usage">
                <UsageCard usage={activeUsage} />
              </div>
            )}
          </section>
        </div>

        {result && (
          <section
            aria-labelledby="results-title"
            aria-live="polite"
            className="results-dashboard"
          >
            <div className="results-topbar">
              <div>
                <p className="eyebrow">
                  <span className="eyebrow-dot" />
                  Your travel brief is ready
                </p>
                <h2 id="results-title">A trip taking shape.</h2>
              </div>
              <button
                className="button button-quiet"
                onClick={startOver}
                type="button"
              >
                Plan another trip <span aria-hidden="true">↗</span>
              </button>
            </div>

            <div className="results-layout">
              <aside
                aria-label="Parsed trip details"
                className="panel summary-panel"
              >
                <p className="card-overline">
                  <span className="step-pill">03</span>
                  Trip snapshot
                </p>
                <dl className="summary-list">
                  <SpecItem label="From" value={result.spec.origin} />
                  <SpecItem label="Going to" value={result.spec.destination} />
                  <SpecItem label="When" value={result.spec.dates} />
                  <SpecItem label="Budget" value={result.spec.budget_tier} />
                </dl>
                {result.spec.interests.length > 0 && (
                  <div className="spec-extra">
                    <p className="spec-label">Your interests</p>
                    <div className="tag-list">
                      {result.spec.interests.map((interest, index) => (
                        <span
                          className="interest-tag"
                          key={`${interest}-${index}`}
                        >
                          {interest}
                        </span>
                      ))}
                    </div>
                  </div>
                )}
                {result.search_status &&
                  Object.keys(result.search_status).length > 0 && (
                    <div className="spec-extra">
                      <p className="spec-label">What we checked</p>
                      <ul className="research-list">
                        {Object.entries(result.search_status).map(
                          ([key, status]) => (
                            <li key={key}>
                              <span>{SEARCH_LABELS[key] ?? key}</span>
                              <span
                                className={`research-badge research-${status}`}
                              >
                                {SEARCH_STATUS_LABELS[status] ?? status}
                              </span>
                            </li>
                          ),
                        )}
                      </ul>
                    </div>
                  )}
                {result.search_notes && result.search_notes.length > 0 && (
                  <div className="spec-extra">
                    <p className="spec-label">Research notes</p>
                    <ul className="research-notes">
                      {result.search_notes.map((note, index) => (
                        <li key={`${note}-${index}`}>{note}</li>
                      ))}
                    </ul>
                  </div>
                )}
                {result.usage && (
                  <div className="spec-extra">
                    <UsageCard usage={result.usage} />
                  </div>
                )}
              </aside>

              <article aria-label="Travel brief" className="panel brief-panel">
                <p className="card-overline">
                  <span className="step-pill">04</span>
                  Your travel brief
                </p>
                {result.itinerary_markdown.trim() ? (
                  <div className="markdown-content">
                    <ReactMarkdown remarkPlugins={[remarkGfm]} skipHtml>
                      {result.itinerary_markdown}
                    </ReactMarkdown>
                  </div>
                ) : (
                  <p className="empty-brief">
                    No itinerary details were returned. You can try refining
                    your request and planning again.
                  </p>
                )}
                <p className="brief-disclaimer">
                  Travel details can change. Confirm availability and timings
                  with providers before booking.
                </p>
              </article>
            </div>
          </section>
        )}

        <section
          aria-labelledby="history-title"
          className="panel history-panel"
        >
          <div className="history-heading">
            <div>
              <p className="card-overline">
                <span className="step-pill">↺</span>
                Saved to your account
              </p>
              <h2 id="history-title">Recent trips</h2>
            </div>
            <p className="request-hint">
              Your last 10 completed plans appear here.
            </p>
          </div>
          {trips.length > 0 ? (
            <ul className="history-list">
              {trips.map((trip) => (
                <li key={trip.id}>
                  <button
                    aria-label={`Open trip to ${trip.destination}`}
                    className="history-item"
                    disabled={
                      loadingTripId !== null ||
                      isSubmitting ||
                      job?.status === "needs_input"
                    }
                    onClick={() => void openTrip(trip.id)}
                    type="button"
                  >
                    <span className="history-route">
                      {trip.origin} <span aria-hidden="true">→</span>{" "}
                      {trip.destination}
                    </span>
                    <span className="history-dates">{trip.dates}</span>
                    <span className="history-meta">
                      {trip.total_tokens.toLocaleString()} tokens ·{" "}
                      {trip.cost_usd === null
                        ? "cost unavailable"
                        : formatCost(trip.cost_usd)}
                    </span>
                    <span className="history-open">
                      {loadingTripId === trip.id ? "Loading…" : "Open ↗"}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <p className="history-empty">
              {historyLoaded
                ? "No completed trips yet. Your saved plans will appear here after your first brief is ready."
                : "Loading your recent trips…"}
            </p>
          )}
        </section>
      </div>
      <footer className="app-footer">
        <span>TravelDesk</span>
        <span>Thoughtful journeys begin with a good question.</span>
      </footer>
    </main>
  );
}
