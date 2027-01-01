import { Suspense } from "react";
import { auth } from "@clerk/nextjs/server";
import { TripPlanView } from "@/components/TripPlanView";

export async function ProtectedTripPlan({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  await auth.protect();
  const { id } = await params;
  return <TripPlanView planId={id} />;
}

export default function TripPlanPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  return (
    <Suspense
      fallback={
        <main className="min-h-screen bg-obsidian text-chalk flex items-center justify-center">
          <p aria-live="polite" className="text-sm text-mist">
            Loading trip…
          </p>
        </main>
      }
    >
      <ProtectedTripPlan params={params} />
    </Suspense>
  );
}
