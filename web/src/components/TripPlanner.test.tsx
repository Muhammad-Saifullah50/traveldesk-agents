import type { ReactNode } from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { TripPlanner } from "@/components/TripPlanner";

const clerkMocks = vi.hoisted(() => ({
  getToken: vi.fn(),
  signOut: vi.fn(),
}));

vi.mock("@clerk/nextjs", () => ({
  useAuth: () => ({ getToken: clerkMocks.getToken }),
  useClerk: () => ({ signOut: clerkMocks.signOut }),
  useUser: () => ({
    isLoaded: true,
    isSignedIn: true,
    user: { firstName: "Ada" },
  }),
  SignInButton: ({ children }: { children: ReactNode }) => <>{children}</>,
  SignUpButton: ({ children }: { children: ReactNode }) => <>{children}</>,
}));

const fetchMock = vi.fn<typeof fetch>();

const quotaPayload = {
  limit: 10,
  used: 1,
  remaining: 9,
  reset_at: "2026-12-31T00:00:00Z",
};

const usagePayload = {
  requests: 12,
  priced_requests: 12,
  input_tokens: 1_200,
  output_tokens: 300,
  total_tokens: 1_500,
  cached_tokens: 100,
  reasoning_tokens: 0,
  cost_usd: 0.0123,
  cost_source: "openrouter",
  by_agent: [
    {
      agent: "Travel Orchestrator",
      model: "openrouter/example/model",
      requests: 2,
      priced_requests: 2,
      input_tokens: 400,
      output_tokens: 100,
      total_tokens: 500,
      cost_usd: 0.004,
    },
  ],
};

const successPayload = {
  status: "success",
  spec: {
    origin: "Karachi",
    destination: "Lisbon",
    dates: "September 2026",
    budget_tier: "mid-range",
    interests: ["food", "architecture"],
    search_plan: ["attractions", "logistics"],
  },
  itinerary_markdown: [
    "# Lisbon Travel Brief",
    "",
    "- Visit the **markets**",
    "",
    "[Local guide](https://example.test/lisbon)",
  ].join("\n"),
  search_status: {
    flights: "skipped",
    attractions: "completed",
  },
  search_notes: [
    "Flight search skipped because no explicit travel date was provided.",
  ],
  usage: usagePayload,
};

const completedSteps = [
  {
    key: "parse",
    label: "Understanding your trip",
    status: "completed",
    detail: "Lisbon · September 2026",
  },
  {
    key: "attractions",
    label: "Finding attractions & experiences",
    status: "completed",
    detail: "6 provider results",
  },
  {
    key: "synthesize",
    label: "Writing your travel brief",
    status: "completed",
    detail: "Travel brief ready",
  },
];

function jobPayload(overrides: Record<string, unknown> = {}) {
  return {
    id: "job_123",
    status: "succeeded",
    steps: completedSteps,
    result: successPayload,
    usage: usagePayload,
    error: null,
    created_at: "2026-12-30T00:00:00Z",
    updated_at: "2026-12-30T00:00:02Z",
    ...overrides,
  };
}

function jsonResponse(payload: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => payload,
  } as Response;
}

type ApiHandler = () => Response | Promise<Response>;
type ApiHandlers = {
  quota?: ApiHandler;
  trips?: ApiHandler;
  jobStart?: ApiHandler;
  jobPoll?: ApiHandler;
  answers?: (body: { answers: unknown[] }) => Response | Promise<Response>;
  tripDetail?: (id: string) => Response | Promise<Response>;
};

type RecordedCall = {
  url: string;
  method: string;
  headers: Record<string, string>;
  body?: unknown;
};

function headerRecord(headers: HeadersInit | undefined): Record<string, string> {
  if (!headers) return {};
  if (headers instanceof Headers) return Object.fromEntries(headers.entries());
  if (Array.isArray(headers)) return Object.fromEntries(headers);
  return { ...headers };
}

function installApi(handlers: ApiHandlers = {}) {
  const calls: RecordedCall[] = [];
  fetchMock.mockImplementation(async (input, init) => {
    const url = String(input);
    const method = (init?.method ?? "GET").toUpperCase();
    let body: unknown;
    if (typeof init?.body === "string") {
      body = JSON.parse(init.body);
    }
    calls.push({
      url,
      method,
      headers: headerRecord(init?.headers),
      body,
    });

    const path = new URL(url).pathname;
    if (method === "GET" && path === "/plan/quota") {
      return (handlers.quota ?? (() => jsonResponse(quotaPayload)))();
    }
    if (method === "GET" && path === "/plan/trips") {
      return (handlers.trips ?? (() => jsonResponse([])))();
    }
    if (method === "POST" && path === "/plan/jobs") {
      return (
        handlers.jobStart ?? (() => jsonResponse(jobPayload(), 202))
      )();
    }
    const answerMatch = path.match(/^\/plan\/jobs\/([^/]+)\/answers$/);
    if (method === "POST" && answerMatch) {
      const parsed = (body ?? { answers: [] }) as { answers: unknown[] };
      return (
        handlers.answers ??
        (() => jsonResponse(jobPayload({ status: "running" }), 202))
      )(parsed);
    }
    const jobMatch = path.match(/^\/plan\/jobs\/([^/]+)$/);
    if (method === "GET" && jobMatch) {
      return (
        handlers.jobPoll ?? (() => jsonResponse(jobPayload()))
      )();
    }
    const tripMatch = path.match(/^\/plan\/trips\/([^/]+)$/);
    if (method === "GET" && tripMatch) {
      return (
        handlers.tripDetail ??
        (() => jsonResponse(jobPayload({ id: tripMatch[1] })))
      )(decodeURIComponent(tripMatch[1]));
    }
    throw new Error(`Unhandled request: ${method} ${url}`);
  });
  return calls;
}

function callsTo(calls: RecordedCall[], method: string, suffix: RegExp) {
  return calls.filter(
    (call) => call.method === method && suffix.test(new URL(call.url).pathname),
  );
}

async function submitTrip(query = "Plan a trip to Lisbon") {
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Your travel idea"), query);
  await user.click(screen.getByRole("button", { name: /build my trip plan/i }));
  return user;
}

describe("TripPlanner", () => {
  beforeEach(() => {
    fetchMock.mockReset();
    clerkMocks.getToken.mockReset();
    clerkMocks.getToken.mockResolvedValue(null);
    clerkMocks.signOut.mockReset();
    vi.stubGlobal("fetch", fetchMock);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("validates empty and overlong requests without calling the API", async () => {
    const user = userEvent.setup();
    render(<TripPlanner />);

    await user.click(
      screen.getByRole("button", { name: /build my trip plan/i }),
    );
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Tell us a little about the trip you have in mind.",
    );

    fireEvent.change(screen.getByLabelText("Your travel idea"), {
      target: { value: "a".repeat(2_001) },
    });
    await user.click(
      screen.getByRole("button", { name: /build my trip plan/i }),
    );

    expect(screen.getByRole("alert")).toHaveTextContent(
      "Keep your request under 2,000 characters.",
    );
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("starts a background job with the Clerk token and renders the result", async () => {
    clerkMocks.getToken.mockResolvedValue("session-token");
    const calls = installApi();
    const { container } = render(<TripPlanner />);

    await submitTrip("Plan a trip to Lisbon");

    expect(
      await screen.findByRole("heading", { name: "Lisbon Travel Brief" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Lisbon")).toBeInTheDocument();
    expect(screen.getByText("markets")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Local guide" })).toHaveAttribute(
      "href",
      "https://example.test/lisbon",
    );
    expect(screen.getByText("Skipped")).toBeInTheDocument();
    expect(
      screen.getByText(
        "Flight search skipped because no explicit travel date was provided.",
      ),
    ).toBeInTheDocument();

    const jobStarts = callsTo(calls, "POST", /^\/plan\/jobs$/);
    expect(jobStarts).toHaveLength(1);
    expect(jobStarts[0].headers).toMatchObject({
      Authorization: "Bearer session-token",
      "Content-Type": "application/json",
    });
    expect(jobStarts[0].body).toEqual({
      query: "Plan a trip to Lisbon",
    });
    expect(callsTo(calls, "GET", /^\/plan\/quota$/).length).toBeGreaterThan(0);
    expect(
      callsTo(calls, "GET", /^\/plan\/trips$/).length,
    ).toBeGreaterThan(0);
    expect(container.querySelector("script")).not.toBeInTheDocument();
  });

  it("renders markdown while stripping unsafe raw HTML", async () => {
    clerkMocks.getToken.mockResolvedValue("session-token");
    installApi({
      jobStart: () =>
        jsonResponse(
          jobPayload({
            result: {
              ...successPayload,
              itinerary_markdown: [
                "# Safe Brief",
                "",
                "<script>window.pwned = true</script>",
                '<img src="x" onerror="window.pwned = true" />',
                '<iframe src="https://evil.example"></iframe>',
                "",
                "**Safe emphasis**",
              ].join("\n"),
            },
          }),
          202,
        ),
    });
    const { container } = render(<TripPlanner />);

    await submitTrip();

    expect(
      await screen.findByRole("heading", { name: "Safe Brief" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Safe emphasis")).toBeInTheDocument();
    expect(container.querySelector("script")).not.toBeInTheDocument();
    expect(container.querySelector("iframe")).not.toBeInTheDocument();
    expect(container.querySelector("img")).not.toBeInTheDocument();
    expect(container.innerHTML).not.toContain("onerror");
    expect((window as Window & { pwned?: boolean }).pwned).toBeUndefined();
  });

  it("shows live step progress and prevents duplicate submissions", async () => {
    clerkMocks.getToken.mockResolvedValue("session-token");
    const pendingJob = jobPayload({
      status: "pending",
      result: null,
      usage: null,
      steps: [
        {
          key: "parse",
          label: "Understanding your trip",
          status: "pending",
          detail: null,
        },
        {
          key: "hotels",
          label: "Searching hotels",
          status: "pending",
          detail: null,
        },
      ],
    });
    const runningJob = jobPayload({
      status: "running",
      result: null,
      usage: null,
      steps: [
        {
          key: "parse",
          label: "Understanding your trip",
          status: "completed",
          detail: "Lisbon · September 2026",
        },
        {
          key: "hotels",
          label: "Searching hotels",
          status: "running",
          detail: "Contacting search provider…",
        },
      ],
    });
    const pollResponses = [runningJob, jobPayload()];
    const calls = installApi({
      jobStart: () => jsonResponse(pendingJob, 202),
      jobPoll: () => jsonResponse(pollResponses.shift() ?? jobPayload()),
    });
    render(<TripPlanner />);

    await submitTrip();

    await waitFor(() =>
      expect(callsTo(calls, "POST", /^\/plan\/jobs$/)).toHaveLength(1),
    );
    const submitButton = screen.getByRole("button", {
      name: /planning your trip/i,
    });
    expect(submitButton).toBeDisabled();
    expect(screen.getByRole("status")).toHaveTextContent(
      "Starting your trip plan.",
    );

    const form = submitButton.closest("form");
    expect(form).not.toBeNull();
    fireEvent.submit(form!);
    expect(callsTo(calls, "POST", /^\/plan\/jobs$/)).toHaveLength(1);

    expect(
      await screen.findByText("Searching hotels", {}, { timeout: 4000 }),
    ).toBeInTheDocument();
    expect(
      (
        await screen.findAllByText(
          "Contacting search provider…",
          {},
          { timeout: 4000 },
        )
      ).length,
    ).toBeGreaterThan(0);

    expect(
      await screen.findByRole(
        "heading",
        { name: "Lisbon Travel Brief" },
        { timeout: 4000 },
      ),
    ).toBeInTheDocument();
    const polls = callsTo(calls, "GET", /^\/plan\/jobs\/job_123$/);
    expect(polls).toHaveLength(2);
    expect(polls[0].headers).toEqual({
      Authorization: "Bearer session-token",
    });
  });

  it("shows live usage while a job is running", async () => {
    clerkMocks.getToken.mockResolvedValue("session-token");
    const runningUsage = {
      ...usagePayload,
      requests: 2,
      priced_requests: 1,
      cost_usd: null,
      cost_source: null,
      by_agent: usagePayload.by_agent.map((agent) => ({
        ...agent,
        cost_usd: null,
      })),
    };
    const pollResponses = [
      jobPayload({
        status: "running",
        result: null,
        usage: runningUsage,
        steps: [
          {
            key: "parse",
            label: "Understanding your trip",
            status: "running",
            detail: "Reading your request…",
          },
        ],
      }),
      jobPayload(),
    ];
    installApi({
      jobStart: () =>
        jsonResponse(
          jobPayload({
            status: "pending",
            result: null,
            usage: runningUsage,
            steps: [],
          }),
          202,
        ),
      jobPoll: () => jsonResponse(pollResponses.shift() ?? jobPayload()),
    });
    render(<TripPlanner />);

    await submitTrip();

    expect(
      await screen.findByLabelText("LLM usage", {}, { timeout: 4000 }),
    ).toHaveTextContent("Unavailable");
  });

  it("pauses for clarification answers and resumes the same job", async () => {
    clerkMocks.getToken.mockResolvedValue("session-token");
    const needsInput = jobPayload({
      status: "needs_input",
      result: null,
      usage: null,
      questions: [
        {
          id: "dates",
          prompt: "Which exact dates are you travelling?",
          options: ["Sep 12-17", "Flexible"],
        },
        {
          id: "budget",
          prompt: "What budget should we target?",
          options: [],
        },
      ],
      steps: [
        {
          key: "parse",
          label: "Understanding your trip",
          status: "needs_input",
          detail: "Waiting for your answers",
        },
      ],
    });
    const pollResponses = [jobPayload()];
    let submittedAnswers: unknown;
    let quotaCalls = 0;
    const calls = installApi({
      quota: () => {
        quotaCalls += 1;
        return jsonResponse(
          quotaCalls > 1
            ? { ...quotaPayload, used: 2, remaining: 8 }
            : quotaPayload,
        );
      },
      jobStart: () => jsonResponse(needsInput, 202),
      jobPoll: () => jsonResponse(pollResponses.shift() ?? jobPayload()),
      answers: (body) => {
        submittedAnswers = body.answers;
        return jsonResponse(jobPayload({ status: "running" }), 202);
      },
    });
    render(<TripPlanner />);

    const user = await submitTrip();

    expect(
      await screen.findByText("Help us fill in the blanks."),
    ).toBeInTheDocument();
    expect(
      screen.getAllByText("Which exact dates are you travelling?").length,
    ).toBeGreaterThan(0);
    expect(
      screen.getByRole("button", { name: /waiting for your answers/i }),
    ).toBeDisabled();
    expect(await screen.findByText(/8 of 10 plans left today/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Flexible" }));
    await user.click(
      screen.getAllByRole("button", { name: /use best judgment/i })[1],
    );
    await user.click(
      screen.getByRole("button", { name: /continue planning/i }),
    );

    expect(
      await screen.findByRole(
        "heading",
        { name: "Lisbon Travel Brief" },
        { timeout: 4000 },
      ),
    ).toBeInTheDocument();
    expect(submittedAnswers).toEqual([
      { question_id: "dates", answer: "Flexible", skipped: false },
      { question_id: "budget", answer: "", skipped: true },
    ]);
    const answerCalls = callsTo(
      calls,
      "POST",
      /^\/plan\/jobs\/job_123\/answers$/,
    );
    expect(answerCalls).toHaveLength(1);
    expect(callsTo(calls, "POST", /^\/plan\/jobs$/)).toHaveLength(1);
    expect(screen.getByText(/8 of 10 plans left today/)).toBeInTheDocument();
  });

  it("requires an answer or best-judgment skip before continuing", async () => {
    clerkMocks.getToken.mockResolvedValue("session-token");
    installApi({
      jobStart: () =>
        jsonResponse(
          jobPayload({
            status: "needs_input",
            result: null,
            usage: null,
            questions: [
              { id: "dates", prompt: "Which dates?", options: [] },
            ],
          }),
          202,
        ),
    });
    const user = userEvent.setup();
    render(<TripPlanner />);
    await submitTrip();

    expect(
      await screen.findByText("Help us fill in the blanks."),
    ).toBeInTheDocument();
    await user.click(
      screen.getByRole("button", { name: /continue planning/i }),
    );

    expect(screen.getByRole("alert")).toHaveTextContent(
      "Answer each question or choose Use best judgment before continuing.",
    );
  });

  it("shows provider-reported cost and marks totals unavailable when unpriced", async () => {
    clerkMocks.getToken.mockResolvedValue("session-token");
    installApi();
    const { unmount } = render(<TripPlanner />);
    await submitTrip();
    expect(
      await screen.findByRole("heading", { name: "Lisbon Travel Brief" }),
    ).toBeInTheDocument();

    const usageCard = screen.getByLabelText("LLM usage");
    expect(usageCard).toHaveTextContent("12");
    expect(usageCard).toHaveTextContent("1,500");
    expect(usageCard).toHaveTextContent("$0.0123");
    expect(usageCard).toHaveTextContent("Travel Orchestrator");
    unmount();

    const unpricedUsage = {
      ...usagePayload,
      requests: 3,
      priced_requests: 0,
      cost_usd: null,
      cost_source: null,
      by_agent: [],
    };
    installApi({
      jobStart: () =>
        jsonResponse(
          jobPayload({
            usage: unpricedUsage,
            result: { ...successPayload, usage: unpricedUsage },
          }),
          202,
        ),
    });
    render(<TripPlanner />);
    await submitTrip();
    expect(
      await screen.findByRole("heading", { name: "Lisbon Travel Brief" }),
    ).toBeInTheDocument();
    const unavailableCard = screen.getByLabelText("LLM usage");
    expect(unavailableCard).toHaveTextContent("3");
    expect(unavailableCard).toHaveTextContent("1,500");
    expect(unavailableCard).toHaveTextContent("Unavailable");
    expect(unavailableCard).toHaveTextContent(
      "OpenRouter did not report a cost for every call",
    );
  });

  it("loads quota and recent trips, and opens a saved trip", async () => {
    clerkMocks.getToken.mockResolvedValue("session-token");
    const calls = installApi({
      trips: () =>
        jsonResponse([
          {
            id: "plan_saved_1",
            query: "Plan Lisbon",
            origin: "Karachi",
            destination: "Lisbon",
            dates: "September 2026",
            created_at: "2026-12-29T10:00:00Z",
            total_tokens: 1_500,
            cost_usd: null,
          },
        ]),
      tripDetail: (id) =>
        jsonResponse(
          jobPayload({
            id,
            usage: null,
            result: { ...successPayload, usage: null },
          }),
        ),
    });
    const user = userEvent.setup();
    render(<TripPlanner />);

    expect(await screen.findByText(/9 of 10 plans left today/)).toBeInTheDocument();
    expect(await screen.findByRole("heading", { name: "Recent trips" })).toBeInTheDocument;
    const openButton = await screen.findByRole("button", {
      name: "Open trip to Lisbon",
    });
    expect(openButton).toHaveTextContent("1,500 tokens");
    expect(openButton).toHaveTextContent("cost unavailable");

    await user.click(openButton);

    expect(
      await screen.findByRole("heading", { name: "Lisbon Travel Brief" }),
    ).toBeInTheDocument();
    expect(screen.queryByLabelText("LLM usage")).not.toBeInTheDocument();
    const detailCalls = callsTo(
      calls,
      "GET",
      /^\/plan\/trips\/plan_saved_1$/,
    );
    expect(detailCalls).toHaveLength(1);
    expect(detailCalls[0].headers).toEqual({
      Authorization: "Bearer session-token",
    });
  });

  it("refreshes quota and trips after a job succeeds", async () => {
    clerkMocks.getToken.mockResolvedValue("session-token");
    let quotaCalls = 0;
    let tripCalls = 0;
    installApi({
      quota: () => {
        quotaCalls += 1;
        return jsonResponse({
          ...quotaPayload,
          used: quotaCalls > 1 ? 2 : 1,
          remaining: quotaCalls > 1 ? 8 : 9,
        });
      },
      trips: () => {
        tripCalls += 1;
        return jsonResponse(
          tripCalls > 1
            ? [
                {
                  id: "plan_new",
                  query: "Plan a trip to Lisbon",
                  origin: "Karachi",
                  destination: "Lisbon",
                  dates: "September 2026",
                  created_at: "2026-12-30T00:00:00Z",
                  total_tokens: 1_500,
                  cost_usd: 0.0123,
                },
              ]
            : [],
        );
      },
    });
    render(<TripPlanner />);

    expect(
      await screen.findByText(/9 of 10 plans left today/),
    ).toBeInTheDocument();
    expect(
      await screen.findByText(/No completed trips yet/),
    ).toBeInTheDocument();

    await submitTrip();

    expect(
      await screen.findByRole(
        "heading",
        { name: "Lisbon Travel Brief" },
        { timeout: 4000 },
      ),
    ).toBeInTheDocument();
    expect(
      await screen.findByRole("button", { name: "Open trip to Lisbon" }),
    ).toBeInTheDocument();
    await waitFor(() =>
      expect(
        screen.getByText(/8 of 10 plans left today/),
      ).toBeInTheDocument(),
    );
  });

  it("handles a daily quota 429 response and refreshes remaining plans", async () => {
    clerkMocks.getToken.mockResolvedValue("session-token");
    let quotaCalls = 0;
    installApi({
      quota: () => {
        quotaCalls += 1;
        return jsonResponse(
          quotaCalls > 1
            ? { ...quotaPayload, used: 10, remaining: 0 }
            : quotaPayload,
        );
      },
      jobStart: () =>
        jsonResponse(
          { detail: "Daily plan limit reached. Try again tomorrow." },
          429,
        ),
    });
    render(<TripPlanner />);
    await screen.findByText(/9 of 10 plans left today/);

    await submitTrip();

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Daily plan limit reached. Try again tomorrow.",
    );
    await waitFor(() =>
      expect(
        screen.getByText(/0 of 10 plans left today · resets 00:00 UTC/),
      ).toBeInTheDocument(),
    );
  });

  it("reports an expired session without calling the API", async () => {
    clerkMocks.getToken.mockResolvedValue(null);
    render(<TripPlanner />);

    await submitTrip();

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Your session has expired. Sign in again to continue.",
    );
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("surfaces API errors and allows retrying", async () => {
    clerkMocks.getToken.mockResolvedValue("session-token");
    let attempts = 0;
    installApi({
      jobStart: () => {
        attempts += 1;
        if (attempts === 1) {
          return jsonResponse(
            {
              detail:
                "Travel planning failed because an upstream service was unavailable.",
            },
            502,
          );
        }
        return jsonResponse(jobPayload(), 202);
      },
    });
    render(<TripPlanner />);

    await submitTrip();

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Travel planning failed because an upstream service was unavailable.",
    );
    expect(screen.getByLabelText("Your travel idea")).toHaveValue(
      "Plan a trip to Lisbon",
    );

    await userEvent
      .setup()
      .click(screen.getByRole("button", { name: /build my trip plan/i }));
    expect(
      await screen.findByRole("heading", { name: "Lisbon Travel Brief" }),
    ).toBeInTheDocument();
  });

  it("handles network errors, failed jobs, and unexpected payloads", async () => {
    clerkMocks.getToken.mockResolvedValue("session-token");
    let startAttempt = 0;
    let pollAttempt = 0;
    installApi({
      jobStart: () => {
        startAttempt += 1;
        if (startAttempt === 1) throw new TypeError("Failed to fetch");
        if (startAttempt === 2) {
          return jsonResponse(
            jobPayload({
              status: "failed",
              result: null,
              error:
                "Travel planning failed because an upstream service was unavailable.",
            }),
            202,
          );
        }
        return jsonResponse({ status: "success" }, 202);
      },
      jobPoll: () => {
        pollAttempt += 1;
        return jsonResponse(jobPayload());
      },
    });
    render(<TripPlanner />);

    await submitTrip();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Failed to fetch",
    );

    await userEvent
      .setup()
      .click(screen.getByRole("button", { name: /build my trip plan/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Travel planning failed because an upstream service was unavailable.",
    );

    await userEvent
      .setup()
      .click(screen.getByRole("button", { name: /build my trip plan/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The planning service returned an unexpected response. Please try again.",
    );
    expect(pollAttempt).toBe(0);
  });

  it("fills an example prompt and resets when planning another trip", async () => {
    clerkMocks.getToken.mockResolvedValue("session-token");
    installApi();
    const user = userEvent.setup();
    render(<TripPlanner />);

    await user.click(screen.getByRole("button", { name: /try an example/i }));
    expect(
      (screen.getByLabelText("Your travel idea") as HTMLTextAreaElement).value,
    ).toContain("Lisbon");

    await user.click(
      screen.getByRole("button", { name: /build my trip plan/i }),
    );
    expect(
      await screen.findByRole("heading", { name: "Lisbon Travel Brief" }),
    ).toBeInTheDocument();

    await user.click(
      screen.getByRole("button", { name: /plan another trip/i }),
    );
    expect(
      screen.queryByRole("heading", { name: "Lisbon Travel Brief" }),
    ).not.toBeInTheDocument();
    expect(screen.getByLabelText("Your travel idea")).toHaveValue("");
  });
});
