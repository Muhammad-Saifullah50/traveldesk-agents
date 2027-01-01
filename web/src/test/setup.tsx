import "@testing-library/jest-dom/vitest";
import type { ComponentProps } from "react";
import { cleanup } from "@testing-library/react";
import { afterEach, vi } from "vitest";

afterEach(() => {
  cleanup();
});

type MockLinkProps = Omit<ComponentProps<"a">, "href"> & {
  href: string | { pathname?: string };
};

vi.mock("next/link", () => ({
  default: ({ href, ...props }: MockLinkProps) => (
    <a
      href={typeof href === "string" ? href : (href.pathname ?? "#")}
      {...props}
    />
  ),
}));
