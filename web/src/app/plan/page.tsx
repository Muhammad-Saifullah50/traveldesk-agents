import { Suspense } from "react";
import { auth } from "@clerk/nextjs/server";
import { TripPlanner } from "@/components/TripPlanner";

export async function ProtectedPlanner() {
  await auth.protect();
  return <TripPlanner />;
}

export default function PlanPage() {
  return (
    <Suspense
      fallback={
        <main className="min-h-screen bg-background text-foreground">
          <div className="flex min-h-full items-center justify-center">
            <p aria-live="polite" className="loading-note">
              Checking your session…
            </p>
          </div>
        </main>
      }
    >
      <ProtectedPlanner />
    </Suspense>
  );
}