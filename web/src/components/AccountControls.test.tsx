import type { ReactNode } from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AccountControls } from "@/components/AccountControls";

const clerkState = vi.hoisted(() => ({
  signOut: vi.fn(),
  userState: {
    isLoaded: true,
    isSignedIn: false,
    user: null as { firstName?: string | null } | null,
  },
}));

vi.mock("@clerk/nextjs", () => ({
  useClerk: () => ({ signOut: clerkState.signOut }),
  useUser: () => clerkState.userState,
  SignInButton: ({ children }: { children: ReactNode }) => <>{children}</>,
  SignUpButton: ({ children }: { children: ReactNode }) => <>{children}</>,
}));

describe("AccountControls", () => {
  beforeEach(() => {
    clerkState.signOut.mockReset();
    clerkState.userState = {
      isLoaded: true,
      isSignedIn: false,
      user: null,
    };
  });

  it("renders sign-in and sign-up controls when signed out", () => {
    render(<AccountControls />);

    expect(screen.getByRole("button", { name: "Sign in" })).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Get started" }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Sign out" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: "My planner" }),
    ).not.toBeInTheDocument();
  });

  it("renders signed-in links and signs out", async () => {
    const user = userEvent.setup();
    clerkState.userState = {
      isLoaded: true,
      isSignedIn: true,
      user: { firstName: "Ada" },
    };

    render(<AccountControls />);

    expect(screen.getByText("Hello, Ada")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "My planner" })).toHaveAttribute(
      "href",
      "/plan",
    );

    await user.click(screen.getByRole("button", { name: "Sign out" }));
    expect(clerkState.signOut).toHaveBeenCalledTimes(1);
  });

  it("renders a placeholder while Clerk is loading", () => {
    clerkState.userState = {
      isLoaded: false,
      isSignedIn: false,
      user: null,
    };

    const { container } = render(<AccountControls />);

    expect(container.querySelector(".account-controls")).toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });
});
