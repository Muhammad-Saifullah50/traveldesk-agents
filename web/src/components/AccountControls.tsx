"use client";

import Link from "next/link";
import { SignInButton, SignUpButton, useClerk, useUser } from "@clerk/nextjs";

export function AccountControls() {
  const { signOut } = useClerk();
  const { isLoaded, isSignedIn, user } = useUser();

  if (!isLoaded) {
    return <div aria-hidden="true" className="flex items-center gap-2.5 min-w-[120px] min-h-9" />;
  }

  return (
    <div className="account-controls flex items-center gap-2.5">
      {!isSignedIn ? (
        <>
          <SignInButton mode="modal" fallbackRedirectUrl="/plan">
            <button className="text-sm font-medium text-chalk/90 hover:text-copper px-3 py-2 rounded-full transition-colors focus-ring" type="button">
              Sign in
            </button>
          </SignInButton>
          <SignUpButton mode="modal" fallbackRedirectUrl="/plan">
            <button className="text-sm font-semibold bg-copper hover:bg-copperdark text-white px-4 py-2 rounded-full shadow-lg shadow-copper/20 transition-all focus-ring" type="button">
              Get started
            </button>
          </SignUpButton>
        </>
      ) : (
        <>
          <span className="account-greeting hidden sm:inline-flex items-center gap-1.5 text-sm text-mist px-1">
            <span className="w-2 h-2 rounded-full bg-seaglass" aria-hidden="true"></span>
            Hello{user?.firstName ? `, ${user.firstName}` : ""}
          </span>
          <Link className="plan-link text-sm font-semibold bg-white/10 hover:bg-white/15 border border-white/15 text-chalk px-4 py-2 rounded-full transition-colors focus-ring" href="/plan">
            My planner
          </Link>
          <button
            className="sign-out text-sm font-medium text-mist hover:text-chalk px-2.5 py-2 rounded-full transition-colors focus-ring"
            onClick={() => signOut()}
            type="button"
          >
            Sign out
          </button>
        </>
      )}
    </div>
  );
}
