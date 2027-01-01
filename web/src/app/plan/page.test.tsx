import { beforeEach, describe, expect, it, vi } from "vitest";
import { ProtectedPlanner } from "@/app/plan/page";
import { TripPlanner } from "@/components/TripPlanner";

const authProtect = vi.hoisted(() => vi.fn());

vi.mock("@clerk/nextjs/server", () => ({
  auth: { protect: authProtect },
}));

describe("ProtectedPlanner", () => {
  beforeEach(() => {
    authProtect.mockReset();
  });

  it("renders the planner only after Clerk protection succeeds", async () => {
    authProtect.mockResolvedValueOnce(undefined);

    const element = await ProtectedPlanner();

    expect(authProtect).toHaveBeenCalledTimes(1);
    expect(element.type).toBe(TripPlanner);
  });

  it("does not render the planner when Clerk protection rejects", async () => {
    authProtect.mockRejectedValueOnce(new Error("NEXT_REDIRECT"));

    await expect(ProtectedPlanner()).rejects.toThrow("NEXT_REDIRECT");
  });
});
