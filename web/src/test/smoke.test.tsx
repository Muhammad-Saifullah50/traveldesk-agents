import type { ReactNode } from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import Home from "@/app/page";
import { TripPlanner } from "@/components/TripPlanner";

const smokeMocks = vi.hoisted(() => ({
  getToken: vi.fn(),
  signOut: vi.fn(),
  push: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: smokeMocks.push }),
}));

vi.mock("@clerk/nextjs", () => ({
  useAuth: () => ({ getToken: smokeMocks.getToken }),
  useClerk: () => ({ signOut: smokeMocks.signOut }),
  useUser: () => ({
    isLoaded: true,
    isSignedIn: true,
    user: { firstName: "Ada" },
  }),
  SignInButton: ({ children }: { children: ReactNode }) => <>{children}</>,
  SignUpButton: ({ children }: { children: ReactNode }) => <>{children}</>,
}));

const fetchMock = vi.fn<typeof fetch>();

describe("request-to-results smoke path", () => {
  beforeEach(() => {
    fetchMock.mockReset();
    smokeMocks.getToken.mockReset();
    vi.stubGlobal("fetch", fetchMock);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("leads from the public home page to the protected trip planner", () => {
    render(<Home />);

    expect(
      screen.getByRole("heading", { name: /grounded travel briefs/i }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: /start planning/i }),
    ).toHaveAttribute("href", "/plan");
  });

  it("submits a request to a controlled backend response and shows the brief", async () => {
    smokeMocks.getToken.mockResolvedValue("smoke-session-token");
    fetchMock.mockResolvedValue({
      ok: true,
      status: 202,
      json: async () => ({
        id: "job_smoke",
        status: "succeeded",
        steps: [
          {
            key: "parse",
            label: "Understanding your trip",
            status: "completed",
            detail: "Kyoto · April 2027",
          },
        ],
        error: null,
        result: {
          status: "success",
          spec: {
            origin: "Karachi",
            destination: "Kyoto",
            dates: "April 2027",
            budget_tier: "mid-range",
            interests: ["gardens", "food"],
            search_plan: ["attractions", "logistics"],
          },
          itinerary_markdown:
            "# Kyoto in Spring\n\n## Day 1\n\n- Morning walk through a garden.",
        },
      }),
    } as Response);
    const user = userEvent.setup();
    render(<TripPlanner />);

    await user.type(
      screen.getByLabelText("Your travel idea"),
      "Plan a food and garden trip to Kyoto in April 2027",
    );
    await user.click(
      screen.getByRole("button", { name: /build my trip plan/i }),
    );

    expect(
      await screen.findByRole("heading", { name: "Kyoto in Spring" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Day 1" })).toBeInTheDocument();
    expect(screen.getByText("Kyoto")).toBeInTheDocument();
    const jobPosts = fetchMock.mock.calls.filter(
      ([input, init]) =>
        String(input).endsWith("/plan/jobs") &&
        (init?.method ?? "GET").toUpperCase() === "POST",
    );
    expect(jobPosts).toHaveLength(1);
    expect(jobPosts[0][1]?.headers).toMatchObject({
      Authorization: "Bearer smoke-session-token",
    });
  });
});
