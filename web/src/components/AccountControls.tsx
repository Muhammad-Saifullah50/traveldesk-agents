"use client";

import Link from "next/link";
import { SignInButton, SignUpButton, useClerk, useUser } from "@clerk/nextjs";

export function AccountControls() {
  const { signOut } = useClerk();
  const { isLoaded, isSignedIn, user } = useUser();

  if (!isLoaded) {
    return <div aria-hidden="true" className="account-controls" />;
  }

  return (
    <div className="account-controls">
      {!isSignedIn ? (
        <>
          <SignInButton mode="modal" fallbackRedirectUrl="/plan">
            <button className="button button-quiet" type="button">
              Sign in
            </button>
          </SignInButton>
          <SignUpButton mode="modal" fallbackRedirectUrl="/plan">
            <button className="button button-dark" type="button">
              Get started
            </button>
          </SignUpButton>
        </>
      ) : (
        <>
          <span className="account-greeting">
            Hello{user?.firstName ? `, ${user.firstName}` : ""}
          </span>
          <Link className="button button-quiet plan-link" href="/plan">
            My planner
          </Link>
          <button
            className="button button-quiet sign-out"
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
